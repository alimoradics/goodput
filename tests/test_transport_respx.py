"""Integration test of the real HttpxTransport against a mocked network (RESPX).

Verifies the transport maps real httpx responses/errors into goodput's
ResponseView/ErrorClass correctly, end-to-end through the engine (brief §22, §36).
"""

from __future__ import annotations

import httpx
import pytest
import respx

import goodput as gp
from goodput.engine import Engine
from goodput.models import ErrorClass, Outcome
from goodput.sinks.memory import MemorySink

pytestmark = pytest.mark.anyio


@respx.mock
async def test_engine_against_mocked_http():
    route = respx.get("https://api.test/health").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    cfg = gp.EngineConfig(global_concurrency=gp.fixed(4), mode=gp.Mode.MANUAL)
    sink = MemorySink()
    engine = Engine(cfg, sinks=[sink], seed=1)
    async with engine:
        run = await engine.run(
            gp.repeat(gp.Request("GET", "https://api.test/health"), times=20)
        )
    assert run.report.successful == 20
    assert route.call_count == 20
    assert all(r.outcome is Outcome.SUCCESS for r in sink.results)


@respx.mock
async def test_engine_handles_429_throttle():
    respx.get("https://api.test/x").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "0"})
    )
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(2),
        mode=gp.Mode.MANUAL,
        retry=gp.RetryPolicy(max_attempts=1),
        circuit_enabled=False,
    )
    sink = MemorySink()
    engine = Engine(cfg, sinks=[sink], seed=1)
    async with engine:
        run = await engine.run(gp.repeat(gp.Request("GET", "https://api.test/x"), times=10))
    assert run.report.throttled == 10


@respx.mock
async def test_engine_maps_connect_error():
    respx.get("https://down.test/x").mock(side_effect=httpx.ConnectError("refused"))
    cfg = gp.EngineConfig(
        global_concurrency=gp.fixed(2),
        mode=gp.Mode.MANUAL,
        retry=gp.RetryPolicy(max_attempts=1),
        circuit_enabled=False,
    )
    sink = MemorySink()
    engine = Engine(cfg, sinks=[sink], seed=1)
    async with engine:
        await engine.run(gp.repeat(gp.Request("GET", "https://down.test/x"), times=5))
    assert all(r.error_class is ErrorClass.CONNECT for r in sink.results)
