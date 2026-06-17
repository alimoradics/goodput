"""The execution engine: bounded pipeline + closed control loop (brief §4, §17, §10).

Pipeline (all bounded):

    source ──► ingress queue ──► worker pool ──► result queue ──► sinks
                                     │
                                 controller loop (periodic)

Concurrency is bounded by an :class:`anyio.CapacityLimiter` whose total tracks
the ``global_concurrency`` knob. Workers are bounded in number (we do **not**
create a task per request — brief §15). A periodic controller task samples
metrics and adjusts only ADAPTIVE / BOUNDED_ADAPTIVE knobs (brief §5), recording
an auditable :class:`~goodput.control.base.Decision` for every change.

Every permit is acquired/released safely under success, failure, timeout,
cancellation, and shutdown (brief §17, §43) via ``try/finally`` and structured
concurrency (the task group guarantees cleanup).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

import anyio

if TYPE_CHECKING:
    from anyio.streams.memory import (
        MemoryObjectReceiveStream,
        MemoryObjectSendStream,
    )

from .checkpoint import CheckpointStore
from .circuit import CircuitRegistry
from .classify import Classifiers
from .clock import Clock, MonotonicClock
from .config import EngineConfig, Mode
from .control.base import Controller, Sample
from .control.goodput import GoodputController
from .events import Event, EventBus, EventType
from .exceptions import AuthorizationError
from .models import (
    AttemptRecord,
    ErrorClass,
    LogicalRequest,
    LogicalResult,
    Outcome,
    ThrottleSignal,
)
from .ratelimit import ScopedRateLimiter
from .redaction import Redactor
from .report import MetricsAccumulator, Report
from .retry import RetryBudget, decide_retry
from .routing.health import RouteHealthTracker
from .routing.route import RoutePool
from .routing.selector import GoodputAwareSelector, RouteSelector
from .scope import make_scope_resolver
from .sinks.base import ResultSink, SinkFailurePolicy
from .sinks.memory import MemorySink
from .sources import RequestSource
from .transport import HttpxTransport, Transport


@dataclass
class RunResult:
    """What :meth:`Engine.run` returns: the report plus the primary sink."""

    report: Report
    sink: ResultSink


class Engine:
    """The adaptive HTTP execution engine.

    Use as an async context manager::

        async with Engine(config) as engine:
            result = await engine.run(source)
    """

    def __init__(
        self,
        config: EngineConfig | None = None,
        *,
        transport: Transport | None = None,
        classifiers: Classifiers | None = None,
        routes: RoutePool | None = None,
        selector: RouteSelector | None = None,
        controller: Controller | None = None,
        sinks: list[ResultSink] | None = None,
        clock: Clock | None = None,
        redactor: Redactor | None = None,
        checkpoint: CheckpointStore | None = None,
        seed: int = 0,
    ) -> None:
        self.config = config or EngineConfig()
        self.clock = clock or MonotonicClock()
        self.transport = transport or HttpxTransport(
            verify_tls=self.config.verify_tls,
            http2=self.config.http2,
            max_redirects=self.config.max_redirects,
            max_response_bytes=self.config.max_response_bytes,
        )
        self.classifiers = classifiers or Classifiers.default()
        self.routes = routes or RoutePool.single_direct()
        self.selector = selector or GoodputAwareSelector()
        self.controller = controller or GoodputController()
        self.redactor = redactor or Redactor()
        self.checkpoint = checkpoint
        self._resumed_ids: set[str] = set()
        self.bus = EventBus()
        self._rng = random.Random(seed)

        primary = MemorySink() if not sinks else sinks[0]
        self._sinks: list[ResultSink] = sinks or [primary]
        self._primary_sink = self._sinks[0]

        # Control knobs (working copies the controller may update).
        self._concurrency = self.config.global_concurrency
        self._rate = self.config.request_rate

        # Concurrency limiter: total tracks the concurrency knob. Created lazily
        # inside run() so it binds to the correct running event loop.
        self._limiter: anyio.CapacityLimiter | None = None

        # Rate limiter (pacing). Disabled knob → unpaced.
        rate_value = self._rate.current() if self._rate.enabled else None
        self._ratelimiter = ScopedRateLimiter(
            rate=rate_value,
            capacity=(rate_value or 1.0),
            clock=self.clock,
        )

        self._circuits = (
            CircuitRegistry(self.config.circuit, clock=self.clock)
            if self.config.circuit_enabled
            else None
        )
        self._health = RouteHealthTracker(clock=self.clock)
        self._scope = make_scope_resolver(self.config.throttle_scope)
        self._retry_budget = RetryBudget(ratio=self.config.retry_budget_ratio)

        self.metrics = MetricsAccumulator()
        self._stop = anyio.Event()
        self._emergency = False
        self._closed = False

    # -- lifecycle -------------------------------------------------------------

    async def __aenter__(self) -> Engine:
        for sink in self._sinks:
            await sink.open()
        if self.checkpoint is not None:
            self._resumed_ids = self.checkpoint.load()
            self.checkpoint.open()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        for sink in self._sinks:
            try:
                await sink.aclose()
            except Exception:
                self.bus.emit(Event(EventType.SINK_FAILURE, self.clock.now(), {"phase": "close"}))
        if self.checkpoint is not None:
            self.checkpoint.close()
        await self.transport.aclose()

    def emergency_stop(self) -> None:
        """Trigger an immediate, cooperative stop (brief §2, §33)."""
        self._emergency = True
        self._stop.set()

    # -- authorization ---------------------------------------------------------

    def _check_authorization(self, request_url: str) -> None:
        auth = self.config.authorization
        if not auth.allowed_hosts and not auth.denied_hosts:
            return
        from .scope import _host_of

        host = _host_of(request_url).split(":")[0]
        if auth.denied_hosts and host in auth.denied_hosts:
            raise AuthorizationError(f"host {host!r} is in the deny list")
        if auth.allowed_hosts and host not in auth.allowed_hosts:
            raise AuthorizationError(
                f"host {host!r} is not in the allowed hosts {auth.allowed_hosts}"
            )

    # -- run -------------------------------------------------------------------

    async def run(self, source: RequestSource) -> RunResult:
        """Execute a workload to completion (or until a stop condition)."""
        self.metrics.started_at = self.clock.now()
        init_conc = int(self._concurrency.current() or 1)
        self._limiter = anyio.CapacityLimiter(max(1, init_conc))
        self.bus.emit(Event(EventType.RUN_STARTED, self.metrics.started_at, {
            "objective": self.config.objective.value,
            "mode": self.config.mode.value,
        }))

        ingress_send, ingress_recv = anyio.create_memory_object_stream(
            max_buffer_size=self.config.ingress_queue_size
        )

        worker_count = self._worker_count()
        try:
            async with anyio.create_task_group() as tg:
                # Background loops: controller (adaptive modes) + safety watchdog.
                # They run for the lifetime of the work and are cancelled below.
                if self.config.mode in (Mode.ADAPTIVE, Mode.ASSISTED, Mode.EXPERIMENTAL):
                    tg.start_soon(self._control_loop)
                tg.start_soon(self._watchdog, tg)

                # Work group: producer + bounded worker pool. When this inner
                # group completes (source exhausted and queue drained), the work
                # is done and we stop the background loops.
                async with anyio.create_task_group() as work_tg:
                    work_tg.start_soon(self._producer, source, ingress_send)
                    for _ in range(worker_count):
                        work_tg.start_soon(self._worker, ingress_recv.clone())
                    ingress_recv.close()

                # Work finished: signal stop and tear down background loops.
                self._stop.set()
                tg.cancel_scope.cancel()
        finally:
            self.metrics.stopped_at = self.clock.now()
            if not self.metrics.stopping_reason:
                self.metrics.stopping_reason = "source exhausted"
            if self._emergency:
                self.metrics.stopping_reason = "emergency stop"

        self.bus.emit(Event(EventType.RUN_STOPPED, self.metrics.stopped_at, {
            "reason": self.metrics.stopping_reason,
        }))
        return RunResult(report=self.metrics.build(), sink=self._primary_sink)

    def _worker_count(self) -> int:
        """Number of worker tasks. Bounded by the max possible concurrency.

        Workers are cheap; the *limiter* enforces real concurrency. We cap worker
        count at the knob's maximum (or a sane default) so we never spawn an
        unbounded number of tasks (brief §4, §15).
        """
        if self._concurrency.maximum is not None:
            cap = int(self._concurrency.maximum)
        elif self._concurrency.value is not None:
            cap = int(self._concurrency.value)
        else:
            cap = 50
        return max(1, min(cap, self.config.safety.absolute_max_concurrency))

    async def _producer(
        self, source: RequestSource, send: MemoryObjectSendStream[LogicalRequest]
    ) -> None:
        generated = 0
        try:
            async for lr in source:
                if self._stop.is_set():
                    break
                # Resume: skip logical requests already recorded terminal (brief §29).
                if lr.id in self._resumed_ids:
                    self.metrics.skipped += 1
                    continue
                ceiling = self.config.safety.max_logical_requests
                if ceiling is not None and generated >= ceiling:
                    self.metrics.stopping_reason = f"max_logical_requests={ceiling} reached"
                    self._stop.set()
                    break
                lr.enqueued_at = self.clock.now()
                generated += 1
                self.metrics.generated += 1
                self.bus.emit(Event(EventType.REQUEST_QUEUED, lr.enqueued_at, {"id": lr.id}))
                await send.send(lr)  # backpressure when ingress is full
        finally:
            await send.aclose()

    async def _worker(self, recv: MemoryObjectReceiveStream[LogicalRequest]) -> None:
        async with recv:
            async for lr in recv:
                if self._stop.is_set():
                    # Drain remaining as skipped.
                    self.metrics.skipped += 1
                    continue
                await self._execute_logical(lr)

    # -- logical-request execution --------------------------------------------

    async def _execute_logical(self, lr: LogicalRequest) -> None:
        """Run one logical request to a terminal state (with retries)."""
        try:
            self._check_authorization(lr.request.url)
        except AuthorizationError as exc:
            result = LogicalResult(
                logical_id=lr.id,
                outcome=Outcome.SKIPPED,
                error_class=ErrorClass.NONE,
                reason=str(exc),
            )
            await self._finalize(lr, result)
            return

        # Deadline check: do not start after the request's absolute deadline.
        if lr.request.deadline is not None and self.clock.now() > lr.request.deadline:
            await self._finalize(
                lr,
                LogicalResult(logical_id=lr.id, outcome=Outcome.EXPIRED, expired=True,
                              reason="deadline passed before start"),
            )
            return

        attempts: list[AttemptRecord] = []
        self._retry_budget.on_request()
        attempt_number = 0
        excluded_routes: set[str] = set()
        start = self.clock.now()

        while True:
            attempt_number += 1
            route = self.selector.select(
                self.routes.active(),
                health=self._health,
                rng=self._rng.random(),
                exclude=frozenset(excluded_routes),
            )
            if route is None:
                attempts.append(AttemptRecord(
                    attempt_number=attempt_number,
                    started_at=self.clock.now(),
                    finished_at=self.clock.now(),
                    error_class=ErrorClass.CONNECT,
                    error_message="no available route",
                ))
                await self._finalize(lr, self._terminal(lr, attempts, Outcome.FAILURE,
                                                         ErrorClass.CONNECT, "no available route", start))
                return

            self.bus.emit(Event(EventType.ROUTE_SELECTED, self.clock.now(),
                                {"id": lr.id, "route": route.id}))

            scope_key = self._scope(lr.request, route)

            # Circuit-breaker admission.
            if self._circuits is not None:
                breaker = self._circuits.breaker(scope_key)
                if not breaker.allow():
                    excluded_routes.add(route.id)
                    if len(excluded_routes) >= len(self.routes.active()):
                        await self._finalize(lr, self._terminal(
                            lr, attempts, Outcome.FAILURE, ErrorClass.UNKNOWN,
                            "all circuits open", start))
                        return
                    attempt_number -= 1  # this admission attempt does not count
                    continue

            # Rate-limiter pacing (open-loop) keyed by scope.
            limiter_wait = await self._ratelimiter.acquire(scope_key, lr.request.weight)

            # Concurrency permit (closed-loop). try/finally guarantees release.
            attempt = AttemptRecord(
                attempt_number=attempt_number,
                route_id=route.id,
                source_ip=route.local_address,
                started_at=self.clock.now(),
                limiter_wait=limiter_wait,
                queue_wait=(self.clock.now() - (lr.enqueued_at or self.clock.now())),
            )
            self._health.on_start(route.id)
            self.bus.emit(Event(EventType.ATTEMPT_STARTED, attempt.started_at,
                                {"id": lr.id, "attempt": attempt_number, "route": route.id}))
            classification = None
            assert self._limiter is not None  # set at run() start
            async with self._limiter:
                try:
                    timeout = lr.request.timeout or self.config.default_timeout
                    outcome = await self.transport.execute(route, lr.request, timeout=timeout)
                    view = outcome.view
                    view.now_epoch = None
                    classification = self.classifiers.classify(view)
                    attempt.status_code = view.status_code
                    attempt.bytes_received = outcome.bytes_received
                    attempt.finished_at = self.clock.now()
                    attempt.error_class = classification.error_class
                    attempt.throttle = classification.throttle
                finally:
                    self._health.on_finish(route.id)

            attempts.append(attempt)

            # Update health + circuit + budget.
            succeeded = classification.outcome is Outcome.SUCCESS
            throttled = (
                classification.throttle is not None and classification.throttle.throttled
            )
            self._health.record(
                route.id,
                success=succeeded,
                error_class=classification.error_class,
                throttled=throttled,
                latency=attempt.duration,
            )
            if self._circuits is not None:
                self._circuits.breaker(scope_key).record(
                    success=succeeded, error_class=classification.error_class
                )
            self.bus.emit(Event(EventType.ATTEMPT_COMPLETED, self.clock.now(), {
                "id": lr.id, "attempt": attempt_number, "route": route.id,
                "status": attempt.status_code, "outcome": classification.outcome.value,
            }))

            if throttled and classification.throttle is not None:
                self.bus.emit(Event(EventType.THROTTLE_DETECTED, self.clock.now(),
                                    {"id": lr.id, "route": route.id,
                                     "evidence": list(classification.throttle.evidence)}))

            if succeeded:
                self._retry_budget.on_success()
                await self._finalize(lr, self._terminal(
                    lr, attempts, Outcome.SUCCESS, ErrorClass.NONE, "success", start))
                return

            # Decide on retry.
            remaining = None
            if lr.request.deadline is not None:
                remaining = lr.request.deadline - self.clock.now()
            decision = decide_retry(
                request=lr.request,
                classification=classification,
                attempt_number=attempt_number,
                policy=self.config.retry,
                budget=self._retry_budget,
                rng=self._rng.random(),
                now_remaining_deadline=remaining,
            )
            if not decision.should_retry:
                final_outcome = (
                    Outcome.THROTTLED if throttled else Outcome.FAILURE
                )
                await self._finalize(lr, self._terminal(
                    lr, attempts, final_outcome, classification.error_class,
                    decision.reason, start, throttle=classification.throttle))
                return

            if decision.use_alternate_route and len(self.routes.active()) > 1:
                excluded_routes.add(route.id)
            self.bus.emit(Event(EventType.RETRY_SCHEDULED, self.clock.now(),
                                {"id": lr.id, "delay": decision.delay, "reason": decision.reason}))
            await self.clock.sleep(decision.delay)

    def _terminal(
        self,
        lr: LogicalRequest,
        attempts: list[AttemptRecord],
        outcome: Outcome,
        error_class: ErrorClass,
        reason: str,
        start: float,
        *,
        throttle: ThrottleSignal | None = None,
    ) -> LogicalResult:
        last = attempts[-1] if attempts else None
        return LogicalResult(
            logical_id=lr.id,
            outcome=outcome,
            error_class=error_class,
            attempts=attempts,
            final_status=last.status_code if last else None,
            final_route=last.route_id if last else None,
            total_duration=self.clock.now() - start,
            queue_wait=attempts[0].queue_wait if attempts else 0.0,
            limiter_wait=sum(a.limiter_wait for a in attempts),
            throttle=throttle,
            weight=lr.request.weight,
            reason=reason,
        )

    async def _finalize(self, lr: LogicalRequest, result: LogicalResult) -> None:
        now = self.clock.now()
        self.metrics.record_result(result, now)
        # Record terminal IDs for resume (only genuinely terminal outcomes).
        if self.checkpoint is not None and result.outcome in (
            Outcome.SUCCESS, Outcome.FAILURE, Outcome.THROTTLED, Outcome.DEAD_LETTERED
        ):
            self.checkpoint.record(result.logical_id)
        evt = (
            EventType.LOGICAL_SUCCEEDED
            if result.outcome is Outcome.SUCCESS
            else EventType.LOGICAL_FAILED
        )
        self.bus.emit(Event(evt, now, {
            "id": lr.id, "outcome": result.outcome.value,
            "attempts": result.attempt_count, "retries": result.retry_count,
        }))
        await self._write_sinks(result)

    async def _write_sinks(self, result: LogicalResult) -> None:
        for sink in self._sinks:
            try:
                await sink.write(result)
            except Exception:
                self.bus.emit(Event(EventType.SINK_FAILURE, self.clock.now(),
                                    {"policy": sink.failure_policy.value}))
                if sink.failure_policy is SinkFailurePolicy.FAIL_RUN:
                    self.emergency_stop()
                    raise

    # -- control loop ----------------------------------------------------------

    async def _control_loop(self) -> None:
        """Periodically sample metrics and adapt knobs (brief §10)."""
        last_completed = 0
        last_time = self.clock.now()
        while not self._stop.is_set():
            await self.clock.sleep(self.config.control_interval_seconds)
            now = self.clock.now()
            elapsed = now - last_time
            if elapsed <= 0:
                continue
            completed_delta = self.metrics.completed - last_completed
            success_window_rate = self.metrics.goodput_window.rate(now)
            error_ratio = (
                self.metrics.failed / self.metrics.completed if self.metrics.completed else 0.0
            )
            throttle_ratio = (
                self.metrics.throttled / self.metrics.completed if self.metrics.completed else 0.0
            )
            sample = Sample(
                timestamp=now,
                goodput=success_window_rate,
                attempt_rate=completed_delta / elapsed,
                error_ratio=error_ratio,
                throttle_ratio=throttle_ratio,
                in_flight=int(self._limiter.borrowed_tokens) if self._limiter else 0,
                p50_latency=self.metrics.latency_hist.quantile(0.5),
                p95_latency=self.metrics.latency_hist.quantile(0.95),
                p99_latency=self.metrics.latency_hist.quantile(0.99),
                min_latency=self.metrics.latency_hist.min,
                retry_amplification=(
                    self.metrics.attempts / self.metrics.successful
                    if self.metrics.successful else 0.0
                ),
            )
            last_completed = self.metrics.completed
            last_time = now

            # Only adapt if the concurrency knob is adaptive (authority gate).
            if self._concurrency.is_adaptive:
                new_knob, decision = self.controller.decide(
                    self._concurrency.as_float(), sample
                )
                self.metrics.record_decision(decision)
                self.bus.emit(Event(EventType.ADAPTIVE_DECISION, now, decision.to_dict()))
                if decision.accepted and self.config.mode is not Mode.ASSISTED:
                    # Apply: update the integer knob and resize the limiter.
                    new_value = round(new_knob.current() or 1)
                    self._apply_concurrency(new_value)

    def _apply_concurrency(self, new_value: int) -> None:
        new_value = max(1, min(new_value, self.config.safety.absolute_max_concurrency))
        self._concurrency, _, _ = self._concurrency.propose(new_value)
        # Resize the live limiter (anyio supports changing total_tokens).
        if self._limiter is not None:
            self._limiter.total_tokens = new_value

    # -- watchdog --------------------------------------------------------------

    async def _watchdog(self, tg: anyio.abc.TaskGroup) -> None:
        """Enforce max-runtime and emergency-stop ceilings (brief §2)."""
        max_runtime = self.config.safety.max_runtime_seconds
        while not self._stop.is_set():
            await self.clock.sleep(min(0.25, self.config.control_interval_seconds))
            now = self.clock.now()
            if self._emergency:
                self.metrics.stopping_reason = "emergency stop"
                tg.cancel_scope.cancel()
                return
            if max_runtime is not None and now - self.metrics.started_at >= max_runtime:
                self.metrics.stopping_reason = f"max_runtime={max_runtime}s reached"
                self._stop.set()
                # Let in-flight requests finish; producer/workers observe _stop.
                return
