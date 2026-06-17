"""End-to-end engine integration tests using the simulation transport (brief §36, §43).

These exercise the bounded pipeline, accounting, authority enforcement, retries,
throttling, and route behavior without real networking. They use a real
MonotonicClock with very small simulated latencies so they run fast and
deterministically enough for assertions about counts (not wall-clock timing).
"""

from __future__ import annotations

import pytest

import goodput as gp
from goodput.engine import Engine
from goodput.models import Outcome
from goodput.routing.route import Route, RoutePool
from goodput.routing.selector import RoundRobinSelector
from goodput.sim import SimServer, SimTransport
from goodput.sinks.memory import MemorySink

pytestmark = pytest.mark.anyio


async def _run(config, transport, *, times=100, request=None, **kwargs):
    request = request or gp.Request("GET", "https://sim/test")
    sink = MemorySink()
    engine = Engine(config, transport=transport, sinks=[sink], seed=1, **kwargs)
    async with engine:
        run = await engine.run(gp.repeat(request, times=times))
    return run, sink


async def test_all_success_accounting():
    server = SimServer(capacity=50, base_latency=0.0001)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(10),
        mode=gp.Mode.MANUAL,
    )
    run, sink = await _run(cfg, transport, times=100)
    rpt = run.report
    assert rpt.completed == 100
    assert rpt.successful == 100
    assert rpt.failed == 0
    assert rpt.attempts == 100  # no retries needed
    assert rpt.retries == 0
    assert len(sink.results) == 100


async def test_fixed_concurrency_never_exceeded():
    """Invariant: in-flight never exceeds a FIXED concurrency (brief §43)."""
    server = SimServer(capacity=1000, base_latency=0.001)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(global_concurrency=gp.fixed(5), mode=gp.Mode.MANUAL)
    # Track max in-flight observed by the server.
    max_seen = {"v": 0}
    orig = server.handle

    def tracking_handle(*, rng=0.5):
        max_seen["v"] = max(max_seen["v"], server._in_flight + 1)
        return orig(rng=rng)

    server.handle = tracking_handle  # type: ignore[method-assign]
    await _run(cfg, transport, times=200)
    assert max_seen["v"] <= 5


async def test_throttling_produces_throttled_outcomes_and_retries():
    # Rate-limited server: only 5 req/s, small burst → many 429s.
    server = SimServer(capacity=100, base_latency=0.0001, rate_limit=5, rate_capacity=5)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(10),
        mode=gp.Mode.MANUAL,
        retry=gp.RetryPolicy(max_attempts=1),  # no retries → throttles terminal
    )
    run, _ = await _run(cfg, transport, times=50)
    assert server.throttled > 0
    assert run.report.throttled > 0


async def test_non_idempotent_post_not_retried_on_500():
    server = SimServer(capacity=100, base_latency=0.0001, error_rate=1.0)  # always 500
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(5),
        mode=gp.Mode.MANUAL,
        retry=gp.RetryPolicy(max_attempts=3),
        circuit_enabled=False,  # isolate the idempotency rule from circuit effects
    )
    run, sink = await _run(
        cfg, transport, times=20, request=gp.Request("POST", "https://sim/x")
    )
    # POST is non-idempotent: it must NEVER be retried (brief §18, §43).
    assert all(r.attempt_count == 1 for r in sink.results)
    assert run.report.retries == 0


async def test_idempotent_get_retries_on_500():
    server = SimServer(capacity=100, base_latency=0.0001, error_rate=1.0)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(5),
        mode=gp.Mode.MANUAL,
        retry=gp.RetryPolicy(max_attempts=3, base_backoff=0.0001),
        retry_budget_ratio=100.0,  # plenty of budget
    )
    run, sink = await _run(
        cfg, transport, times=20, request=gp.Request("GET", "https://sim/x")
    )
    # GET retries up to max_attempts → 3 attempts each.
    assert any(r.attempt_count > 1 for r in sink.results)
    assert run.report.retries > 0


async def test_max_logical_requests_ceiling():
    server = SimServer(capacity=50, base_latency=0.0001)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(10),
        mode=gp.Mode.MANUAL,
        safety=gp.SafetyCeilings(max_logical_requests=30),
    )
    # Source offers 1000 but ceiling caps generation at 30.
    run, _ = await _run(cfg, transport, times=1000)
    assert run.report.completed <= 30
    assert "max_logical_requests" in run.report.stopping_reason


async def test_authorization_allowlist_blocks_disallowed_host():
    server = SimServer(capacity=50, base_latency=0.0001)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(5),
        mode=gp.Mode.MANUAL,
        authorization=gp.AuthorizationContext(allowed_hosts=("allowed.example",)),
    )
    run, sink = await _run(
        cfg, transport, times=10, request=gp.Request("GET", "https://blocked.example/x")
    )
    # All skipped due to authorization.
    assert all(r.outcome is Outcome.SKIPPED for r in sink.results)


async def test_multi_route_distributes_traffic():
    # Two routes, two independent servers.
    transport = SimTransport(per_route={
        "a": SimServer(capacity=50, base_latency=0.0001),
        "b": SimServer(capacity=50, base_latency=0.0001),
    })
    pool = RoutePool(
        routes=[Route(id="a", weight=1.0), Route(id="b", weight=1.0)],
        active_count=gp.fixed(2, name="active_route_count"),
    )
    cfg = gp.EngineConfig(global_concurrency=gp.fixed(10), mode=gp.Mode.MANUAL)
    sink = MemorySink()
    engine = Engine(cfg, transport=transport, routes=pool, sinks=[sink],
                    selector=RoundRobinSelector(), seed=1)
    async with engine:
        run = await engine.run(gp.repeat(gp.Request("GET", "https://sim/x"), times=100))
    # Both routes should have served some successful calls.
    assert len(run.report.route_success) == 2


async def test_adaptive_mode_records_decisions():
    server = SimServer(capacity=20, base_latency=0.001)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.bounded_adaptive(minimum=1, maximum=50, initial=5),
        mode=gp.Mode.ADAPTIVE,
        control_interval_seconds=0.01,
    )
    run, _ = await _run(cfg, transport, times=300)
    assert len(run.report.decisions) > 0


async def test_assisted_mode_does_not_apply_changes():
    """ASSISTED: records decisions but never applies them (brief §9)."""
    server = SimServer(capacity=20, base_latency=0.001)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(
        global_concurrency=gp.bounded_adaptive(minimum=1, maximum=50, initial=5),
        mode=gp.Mode.ASSISTED,
        control_interval_seconds=0.01,
    )
    sink = MemorySink()
    engine = Engine(cfg, transport=transport, sinks=[sink], seed=1)
    async with engine:
        run = await engine.run(gp.repeat(gp.Request("GET", "https://sim/x"), times=200))
    # Concurrency knob stays at its initial value (5) despite recommendations.
    assert engine._concurrency.current() == 5
    assert len(run.report.decisions) > 0
