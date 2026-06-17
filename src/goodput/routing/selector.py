"""Route selectors (brief §11).

A selector chooses which active, healthy route a request (or retry) uses. The
selection randomness is injected (``rng`` is a 0..1 draw passed by the engine)
so behavior is deterministic under a fixed seed for tests and simulations.

Selectors only ever choose among routes the health tracker reports available;
they never change the route *set* or *active count* (that authority lives in the
:class:`~goodput.routing.route.RoutePool`).
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from typing import Protocol

from .health import RouteHealthTracker
from .route import Route


class RouteSelector(Protocol):
    def select(
        self,
        routes: Sequence[Route],
        *,
        health: RouteHealthTracker,
        rng: float = 0.0,
        exclude: frozenset[str] = frozenset(),
    ) -> Route | None:
        """Pick a route, or ``None`` if none are available."""
        ...


def _available(
    routes: Sequence[Route], health: RouteHealthTracker, exclude: frozenset[str]
) -> list[Route]:
    return [
        r for r in routes if r.enabled and r.id not in exclude and health.is_available(r.id)
    ]


class WeightedRandomSelector:
    """Pick proportionally to each route's ``weight`` (brief §11 weighted)."""

    def select(
        self,
        routes: Sequence[Route],
        *,
        health: RouteHealthTracker,
        rng: float = 0.0,
        exclude: frozenset[str] = frozenset(),
    ) -> Route | None:
        avail = _available(routes, health, exclude)
        if not avail:
            return None
        total = sum(max(0.0, r.weight) for r in avail)
        if total <= 0:
            return avail[0]
        target = rng * total
        cumulative = 0.0
        for r in avail:
            cumulative += max(0.0, r.weight)
            if target <= cumulative:
                return r
        return avail[-1]


class RoundRobinSelector:
    """Rotate through available routes in order (brief §11 round robin)."""

    def __init__(self) -> None:
        self._counter = itertools.count()

    def select(
        self,
        routes: Sequence[Route],
        *,
        health: RouteHealthTracker,
        rng: float = 0.0,
        exclude: frozenset[str] = frozenset(),
    ) -> Route | None:
        avail = _available(routes, health, exclude)
        if not avail:
            return None
        return avail[next(self._counter) % len(avail)]


class LeastInFlightSelector:
    """Pick the available route with the fewest in-flight requests (brief §11)."""

    def select(
        self,
        routes: Sequence[Route],
        *,
        health: RouteHealthTracker,
        rng: float = 0.0,
        exclude: frozenset[str] = frozenset(),
    ) -> Route | None:
        avail = _available(routes, health, exclude)
        if not avail:
            return None
        return min(avail, key=lambda r: health.health(r.id).in_flight)


class GoodputAwareSelector:
    """Bias toward routes with higher success ratio and lower latency (brief §11).

    Combines the health EWMA success ratio with route weight, lightly penalizing
    high-latency routes. Falls back to weighted-random tie-breaking via ``rng``.
    """

    def __init__(self, latency_penalty: float = 0.5) -> None:
        self._latency_penalty = latency_penalty
        self._fallback = WeightedRandomSelector()

    def select(
        self,
        routes: Sequence[Route],
        *,
        health: RouteHealthTracker,
        rng: float = 0.0,
        exclude: frozenset[str] = frozenset(),
    ) -> Route | None:
        avail = _available(routes, health, exclude)
        if not avail:
            return None

        def score(r: Route) -> float:
            h = health.health(r.id)
            lat = h.latency_ewma
            penalty = 1.0 / (1.0 + self._latency_penalty * lat) if lat else 1.0
            return max(1e-6, r.weight * h.success_ratio_ewma * penalty)

        scored = [(score(r), r) for r in avail]
        total = sum(s for s, _ in scored)
        target = rng * total
        cumulative = 0.0
        for s, r in scored:
            cumulative += s
            if target <= cumulative:
                return r
        return scored[-1][1]
