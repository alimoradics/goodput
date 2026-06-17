"""Bounded-memory streaming statistics (brief §27).

Very large workloads cannot retain every measurement. This module provides:

* :class:`LogHistogram` — a fixed-bucket log-linear histogram giving approximate
  latency percentiles in O(1) memory, regardless of sample count. No external
  dependency (HDR/t-digest are optional references, not requirements).
* :class:`EwmaRate` — an exponentially-weighted moving rate for goodput.
* :class:`RollingWindow` — a bounded time-window counter for windowed goodput.

Accuracy is intentionally traded for bounded memory; exact stats are available
for small workloads via :class:`ExactQuantiles`.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field


class LogHistogram:
    """Approximate quantiles over a wide dynamic range in fixed memory.

    Values are bucketed by ``floor(log(value) * resolution)``. With
    ``resolution=20`` the relative bucket error is ~5%, which is fine for latency
    percentiles. Values <= ``min_value`` land in bucket 0; the structure is
    unbounded in *range* but bounded in *memory* because empty buckets cost
    nothing (dict-backed) and the bucket count for any realistic latency range
    is small (a few hundred).
    """

    __slots__ = ("_buckets", "_count", "_max_seen", "_min", "_min_seen", "_resolution", "_sum")

    def __init__(self, *, resolution: int = 20, min_value: float = 1e-4) -> None:
        self._buckets: dict[int, int] = {}
        self._resolution = resolution
        self._min = min_value
        self._count = 0
        self._sum = 0.0
        self._max_seen = 0.0
        self._min_seen = math.inf

    def _index(self, value: float) -> int:
        if value <= self._min:
            return 0
        return int(math.log(value / self._min) * self._resolution) + 1

    def _value_at(self, index: int) -> float:
        if index == 0:
            return self._min
        return self._min * math.exp(index / self._resolution)

    def add(self, value: float) -> None:
        self._buckets[self._index(value)] = self._buckets.get(self._index(value), 0) + 1
        self._count += 1
        self._sum += value
        if value > self._max_seen:
            self._max_seen = value
        if value < self._min_seen:
            self._min_seen = value

    def quantile(self, q: float) -> float:
        """Approximate ``q``-quantile (0..1). Returns 0.0 if empty."""
        if self._count == 0:
            return 0.0
        target = q * self._count
        cumulative = 0
        for index in sorted(self._buckets):
            cumulative += self._buckets[index]
            if cumulative >= target:
                return self._value_at(index)
        return self._max_seen

    @property
    def count(self) -> int:
        return self._count

    @property
    def mean(self) -> float:
        return self._sum / self._count if self._count else 0.0

    @property
    def max(self) -> float:
        return self._max_seen

    @property
    def min(self) -> float:
        return 0.0 if self._min_seen is math.inf else self._min_seen

    def percentiles(self, *qs: float) -> dict[str, float]:
        """Convenience: ``hist.percentiles(50, 95, 99)`` → labelled dict."""
        return {f"p{q:g}": self.quantile(q / 100.0) for q in qs}


@dataclass
class EwmaRate:
    """Exponentially-weighted moving average of an event rate (events/sec).

    Updated by feeding it (count, elapsed) ticks; ``alpha`` weights recent
    observations. Used as a smoothed goodput signal for controllers.
    """

    alpha: float = 0.3
    value: float = 0.0
    _initialized: bool = field(default=False, repr=False)

    def update(self, count: float, elapsed: float) -> float:
        if elapsed <= 0:
            return self.value
        instant = count / elapsed
        if not self._initialized:
            self.value = instant
            self._initialized = True
        else:
            self.value = self.alpha * instant + (1 - self.alpha) * self.value
        return self.value


class RollingWindow:
    """Bounded time-window event counter for windowed goodput (brief §26).

    Stores per-event timestamps within ``window`` seconds; old entries are
    evicted on each query/add. Memory is bounded by ``max_events`` to stay safe
    under extreme rates (oldest dropped, with a recorded drop count).
    """

    def __init__(self, *, window: float = 10.0, max_events: int = 100_000) -> None:
        self._window = window
        self._events: deque[tuple[float, float]] = deque()  # (timestamp, weight)
        self._max = max_events
        self.dropped = 0

    def add(self, now: float, weight: float = 1.0) -> None:
        self._events.append((now, weight))
        if len(self._events) > self._max:
            self._events.popleft()
            self.dropped += 1
        self._evict(now)

    def _evict(self, now: float) -> None:
        cutoff = now - self._window
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()

    def rate(self, now: float) -> float:
        """Events (weighted) per second over the window."""
        self._evict(now)
        if not self._events:
            return 0.0
        total = sum(w for _, w in self._events)
        return total / self._window


@dataclass
class ExactQuantiles:
    """Exact quantiles by retaining all samples — *small* workloads only.

    Guarded by ``max_samples``: once exceeded it stops retaining and flags
    ``overflowed`` so callers know the exactness guarantee was dropped.
    """

    max_samples: int = 1_000_000
    _samples: list[float] = field(default_factory=list)
    overflowed: bool = False

    def add(self, value: float) -> None:
        if len(self._samples) >= self.max_samples:
            self.overflowed = True
            return
        self._samples.append(value)

    def quantile(self, q: float) -> float:
        if not self._samples:
            return 0.0
        ordered = sorted(self._samples)
        idx = min(len(ordered) - 1, int(q * len(ordered)))
        return ordered[idx]

    @property
    def count(self) -> int:
        return len(self._samples)
