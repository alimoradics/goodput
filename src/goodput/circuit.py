"""Circuit breakers (brief §21).

A circuit breaker protects a scope (origin/route/IP/credential/...) from
hammering a failing dependency. States: CLOSED → OPEN (on failure threshold) →
HALF_OPEN (after reset delay; admits limited probes) → CLOSED (on probe success)
or back to OPEN (on probe failure).

Throttle, overload, auth, and transport errors can be weighted differently
(brief §21): by default throttles count toward opening (they indicate the server
wants less traffic) but auth failures do *not* (they will not be fixed by
waiting).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

from .clock import Clock, MonotonicClock
from .models import ErrorClass


class CircuitState(str, enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitConfig:
    failure_threshold: int = 5
    """Consecutive (weighted) failures before opening."""
    error_ratio_threshold: float = 0.5
    min_samples: int = 20
    """Minimum samples in the window before ratio can trip the breaker."""
    reset_seconds: float = 5.0
    half_open_max_probes: int = 3
    window_size: int = 50
    count_throttle_as_failure: bool = True
    count_auth_as_failure: bool = False


@dataclass
class CircuitBreaker:
    """A single circuit breaker for one scope key."""

    config: CircuitConfig = field(default_factory=CircuitConfig)
    clock: Clock = field(default_factory=MonotonicClock)
    state: CircuitState = CircuitState.CLOSED
    _consecutive_failures: int = 0
    _opened_at: float | None = None
    _half_open_probes: int = 0
    _window: list[bool] = field(default_factory=list)  # True = failure

    def _counts_as_failure(self, error_class: ErrorClass) -> bool:
        if error_class is ErrorClass.NONE:
            return False
        if error_class is ErrorClass.THROTTLE and not self.config.count_throttle_as_failure:
            return False
        if error_class is ErrorClass.AUTH and not self.config.count_auth_as_failure:
            return False
        return True

    def allow(self) -> bool:
        """Whether a new attempt may proceed under the current state."""
        if self.state is CircuitState.CLOSED:
            return True
        if self.state is CircuitState.OPEN:
            assert self._opened_at is not None
            if self.clock.now() - self._opened_at >= self.config.reset_seconds:
                self.state = CircuitState.HALF_OPEN
                self._half_open_probes = 0
                return True
            return False
        # HALF_OPEN: admit a bounded number of probes.
        if self._half_open_probes < self.config.half_open_max_probes:
            self._half_open_probes += 1
            return True
        return False

    def record(self, *, success: bool, error_class: ErrorClass = ErrorClass.NONE) -> CircuitState:
        """Record an attempt outcome and return the resulting state."""
        is_failure = (not success) and self._counts_as_failure(error_class)

        self._window.append(is_failure)
        if len(self._window) > self.config.window_size:
            self._window.pop(0)

        if self.state is CircuitState.HALF_OPEN:
            if is_failure:
                self._trip()
            elif success:
                self._close()
            return self.state

        if is_failure:
            self._consecutive_failures += 1
        elif success:
            self._consecutive_failures = 0

        if self._should_trip():
            self._trip()
        return self.state

    def _should_trip(self) -> bool:
        if self._consecutive_failures >= self.config.failure_threshold:
            return True
        if len(self._window) >= self.config.min_samples:
            ratio = sum(self._window) / len(self._window)
            if ratio >= self.config.error_ratio_threshold:
                return True
        return False

    def _trip(self) -> None:
        self.state = CircuitState.OPEN
        self._opened_at = self.clock.now()
        self._half_open_probes = 0

    def _close(self) -> None:
        self.state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at = None
        self._window.clear()


class CircuitRegistry:
    """Circuit breakers keyed by scope (brief §21 scopes)."""

    def __init__(self, config: CircuitConfig | None = None, clock: Clock | None = None) -> None:
        self._config = config or CircuitConfig()
        self._clock = clock or MonotonicClock()
        self._breakers: dict[str, CircuitBreaker] = {}

    def breaker(self, key: str) -> CircuitBreaker:
        b = self._breakers.get(key)
        if b is None:
            b = CircuitBreaker(config=self._config, clock=self._clock)
            self._breakers[key] = b
        return b
