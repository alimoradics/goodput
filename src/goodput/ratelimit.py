"""Rate limiting and pacing (brief §19).

Rate limiting (requests *started* per unit time) is kept strictly separate from
concurrency control (requests *in flight*). This module provides a
:class:`TokenBucket` and a scoped registry so limiter state can be keyed per
route / credential / IP and either **shared** or **isolated** for authorized
throttle-scope testing (brief §13).

The limiter is clock-injectable for deterministic tests and supports weighted
request costs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import anyio

from .clock import Clock, MonotonicClock


@dataclass
class TokenBucket:
    """A monotonic-clock token bucket supporting weighted costs.

    ``rate`` tokens are added per second up to ``capacity`` (burst). Acquiring
    ``cost`` tokens waits until enough have accrued. A ``rate`` of ``None`` means
    *unpaced* (acquire returns immediately). Thread/task-safe within one event
    loop via an internal lock.
    """

    rate: float | None
    capacity: float
    clock: Clock = field(default_factory=MonotonicClock)
    _tokens: float = field(init=False, default=0.0)
    _last: float = field(init=False, default=0.0)
    _lock: anyio.Lock = field(init=False, default_factory=anyio.Lock)

    def __post_init__(self) -> None:
        self._tokens = self.capacity
        self._last = self.clock.now()

    def _refill(self) -> None:
        if self.rate is None:
            return
        now = self.clock.now()
        elapsed = now - self._last
        if elapsed > 0:
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
            self._last = now

    def set_rate(self, rate: float | None, capacity: float | None = None) -> None:
        """Update the rate (and optionally capacity) at runtime, e.g. from a controller."""
        self._refill()
        self.rate = rate
        if capacity is not None:
            self.capacity = capacity
            self._tokens = min(self._tokens, capacity)

    def _time_until(self, cost: float) -> float:
        """Seconds until ``cost`` tokens are available (0 if available now)."""
        self._refill()
        if self.rate is None or self._tokens >= cost:
            return 0.0
        deficit = cost - self._tokens
        return deficit / self.rate

    async def acquire(self, cost: float = 1.0) -> float:
        """Acquire ``cost`` tokens, sleeping if necessary. Returns wait seconds."""
        if self.rate is None:
            return 0.0
        total_wait = 0.0
        async with self._lock:
            # Loop because, after sleeping, time may have advanced unevenly.
            while True:
                wait = self._time_until(cost)
                if wait <= 0:
                    self._refill()
                    self._tokens -= cost
                    return total_wait
                total_wait += wait
                await self.clock.sleep(wait)

    def try_acquire(self, cost: float = 1.0) -> bool:
        """Non-blocking acquire; returns ``True`` if tokens were available."""
        if self.rate is None:
            return True
        self._refill()
        if self._tokens >= cost:
            self._tokens -= cost
            return True
        return False


class ScopedRateLimiter:
    """A registry of token buckets keyed by scope (brief §13, §19).

    Each distinct scope key gets its own bucket. When the user configures
    ISOLATED_FOR_TEST scope, callers pass distinct keys (e.g. per route/IP) so
    limiter state never merges; for SHARED scope, callers pass one common key.
    The limiter itself does not decide policy — it faithfully isolates whatever
    keys it is given, which is exactly what authorized scope testing needs.
    """

    def __init__(
        self,
        *,
        rate: float | None,
        capacity: float | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._rate = rate
        self._capacity = capacity if capacity is not None else (rate or 1.0)
        self._clock = clock or MonotonicClock()
        self._buckets: dict[str, TokenBucket] = {}

    def bucket(self, key: str = "global") -> TokenBucket:
        b = self._buckets.get(key)
        if b is None:
            b = TokenBucket(
                rate=self._rate,
                capacity=max(1.0, self._capacity),
                clock=self._clock,
            )
            self._buckets[key] = b
        return b

    async def acquire(self, key: str = "global", cost: float = 1.0) -> float:
        return await self.bucket(key).acquire(cost)

    def set_rate(self, rate: float | None, key: str | None = None) -> None:
        """Update rate for one scope key, or all keys if ``key`` is None."""
        self._rate = rate
        targets = [self._buckets[key]] if key is not None and key in self._buckets else self._buckets.values()
        for b in targets:
            b.set_rate(rate)

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(self._buckets)
