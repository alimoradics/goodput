"""Route health tracking, quarantine, and recovery (brief §20).

Health is tracked per route with careful failure attribution: a proxy-auth error
must not penalize the origin, and a target-wide outage must not single out one
route (brief §20). The tracker exposes signals the route selector and circuit
breakers consume, and manages quarantine + recovery probing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..clock import Clock, MonotonicClock
from ..models import ErrorClass


@dataclass
class RouteHealth:
    """Rolling health state for a single route."""

    route_id: str
    successes: int = 0
    failures: int = 0
    throttles: int = 0
    consecutive_failures: int = 0
    in_flight: int = 0
    last_success_at: float | None = None
    last_failure_at: float | None = None
    quarantined: bool = False
    quarantined_at: float | None = None
    # EWMA of success (1.0) vs failure (0.0); seeded optimistic.
    success_ratio_ewma: float = 1.0
    latency_ewma: float = 0.0

    @property
    def total(self) -> int:
        return self.successes + self.failures

    @property
    def throttle_ratio(self) -> float:
        return self.throttles / self.total if self.total else 0.0


@dataclass
class RouteHealthTracker:
    """Tracks health for all routes and decides quarantine/recovery."""

    clock: Clock = field(default_factory=MonotonicClock)
    quarantine_threshold: int = 5
    """Consecutive failures (route-attributable) before quarantine."""
    quarantine_seconds: float = 10.0
    ewma_alpha: float = 0.2
    _health: dict[str, RouteHealth] = field(default_factory=dict)

    def health(self, route_id: str) -> RouteHealth:
        h = self._health.get(route_id)
        if h is None:
            h = RouteHealth(route_id=route_id)
            self._health[route_id] = h
        return h

    def on_start(self, route_id: str) -> None:
        self.health(route_id).in_flight += 1

    def on_finish(self, route_id: str) -> None:
        h = self.health(route_id)
        h.in_flight = max(0, h.in_flight - 1)

    @staticmethod
    def _is_route_attributable(error_class: ErrorClass) -> bool:
        """Whether a failure should be blamed on the route vs. the origin/app.

        Connection/TLS/proxy failures point at the route. HTTP status errors and
        application failures point at the origin and must NOT quarantine a route
        (brief §20: do not penalize one route for a target-wide outage).
        """
        return error_class in {
            ErrorClass.DNS,
            ErrorClass.CONNECT,
            ErrorClass.TLS,
            ErrorClass.PROXY,
            ErrorClass.TIMEOUT,
        }

    def record(
        self,
        route_id: str,
        *,
        success: bool,
        error_class: ErrorClass = ErrorClass.NONE,
        throttled: bool = False,
        latency: float | None = None,
    ) -> None:
        h = self.health(route_id)
        now = self.clock.now()
        if success:
            h.successes += 1
            h.consecutive_failures = 0
            h.last_success_at = now
            h.success_ratio_ewma = (
                self.ewma_alpha * 1.0 + (1 - self.ewma_alpha) * h.success_ratio_ewma
            )
            if h.quarantined:
                # A successful recovery probe lifts quarantine.
                h.quarantined = False
                h.quarantined_at = None
        else:
            h.failures += 1
            h.last_failure_at = now
            h.success_ratio_ewma = (
                self.ewma_alpha * 0.0 + (1 - self.ewma_alpha) * h.success_ratio_ewma
            )
            if throttled:
                h.throttles += 1
            if self._is_route_attributable(error_class):
                h.consecutive_failures += 1
                if h.consecutive_failures >= self.quarantine_threshold and not h.quarantined:
                    h.quarantined = True
                    h.quarantined_at = now
            # Origin/app failures do not increment route-attributable counter.
        if latency is not None:
            h.latency_ewma = (
                self.ewma_alpha * latency + (1 - self.ewma_alpha) * h.latency_ewma
                if h.latency_ewma
                else latency
            )

    def is_available(self, route_id: str) -> bool:
        """Whether the route may currently take traffic (quarantine + recovery)."""
        h = self.health(route_id)
        if not h.quarantined:
            return True
        # Allow a recovery probe once the quarantine window elapses.
        assert h.quarantined_at is not None
        return self.clock.now() - h.quarantined_at >= self.quarantine_seconds

    def quarantined_routes(self) -> list[str]:
        return [rid for rid, h in self._health.items() if h.quarantined]
