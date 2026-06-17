"""Deterministic in-memory simulation transport (brief §36, §37).

:class:`SimTransport` implements the :class:`~goodput.transport.Transport`
protocol without any real networking, so controller behavior and engine
invariants can be tested deterministically. It models:

* a server with finite concurrency capacity (latency rises with queue depth);
* a token-bucket rate limit that returns 429 + Retry-After when exhausted;
* per-route capacity and error injection;
* sudden capacity changes and outages.

All timing uses an injected :class:`~goodput.clock.Clock` (a ``ManualClock`` in
tests), so simulations are fully reproducible.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .classify import ResponseView
from .clock import Clock, MonotonicClock
from .models import Request
from .ratelimit import TokenBucket
from .routing.route import Route
from .transport import AttemptOutcome


@dataclass
class SimServer:
    """A simulated origin with capacity, latency, and rate-limit behavior."""

    capacity: int = 10
    """Max concurrent requests served at base latency; beyond this, latency grows."""
    base_latency: float = 0.01
    latency_per_overflow: float = 0.01
    rate_limit: float | None = None
    """Requests/sec the server accepts before issuing 429s."""
    rate_capacity: float = 1.0
    error_rate: float = 0.0
    """Probability [0,1) of a 500 error (driven by an injected rng)."""
    clock: Clock = field(default_factory=MonotonicClock)
    _in_flight: int = field(default=0, init=False)
    _bucket: TokenBucket | None = field(default=None, init=False)
    served: int = field(default=0, init=False)
    throttled: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        if self.rate_limit is not None:
            self._bucket = TokenBucket(
                rate=self.rate_limit, capacity=max(1.0, self.rate_capacity), clock=self.clock
            )

    def set_capacity(self, capacity: int) -> None:
        """Simulate a sudden capacity change (brief §37)."""
        self.capacity = capacity

    def handle(self, *, rng: float = 0.5) -> ResponseView:
        """Process one request and synthesize a response view."""
        now_epoch = None
        # Rate limit check.
        if self._bucket is not None and not self._bucket.try_acquire(1.0):
            self.throttled += 1
            return ResponseView(
                status_code=429,
                headers={"Retry-After": "1"},
                elapsed=self.base_latency,
                now_epoch=now_epoch,
            )
        self._in_flight += 1
        try:
            overflow = max(0, self._in_flight - self.capacity)
            latency = self.base_latency + overflow * self.latency_per_overflow
            if rng < self.error_rate:
                return ResponseView(status_code=500, headers={}, elapsed=latency)
            self.served += 1
            return ResponseView(status_code=200, headers={}, elapsed=latency, body_preview=b"ok")
        finally:
            self._in_flight -= 1


class SimTransport:
    """A Transport backed by one or more :class:`SimServer`s, keyed by route."""

    def __init__(
        self,
        server: SimServer | None = None,
        *,
        per_route: dict[str, SimServer] | None = None,
        clock: Clock | None = None,
        seed: int = 0,
    ) -> None:
        import random

        self._default = server or SimServer(clock=clock or MonotonicClock())
        self._per_route = per_route or {}
        self._clock = clock or MonotonicClock()
        self._rng = random.Random(seed)
        self.closed = False

    def server_for(self, route: Route) -> SimServer:
        return self._per_route.get(route.id, self._default)

    async def execute(self, route: Route, request: Request, *, timeout: float) -> AttemptOutcome:
        server = self.server_for(route)
        view = server.handle(rng=self._rng.random())
        # Simulate latency by advancing/sleeping the clock.
        await self._clock.sleep(view.elapsed)
        return AttemptOutcome(view=view, bytes_received=len(view.body_preview))

    async def aclose(self) -> None:
        self.closed = True
