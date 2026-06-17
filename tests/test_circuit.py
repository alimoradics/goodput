"""Tests for circuit breakers (brief §21)."""

from __future__ import annotations

from goodput.circuit import CircuitBreaker, CircuitConfig, CircuitState
from goodput.clock import ManualClock
from goodput.models import ErrorClass


def test_opens_after_consecutive_failures():
    cb = CircuitBreaker(config=CircuitConfig(failure_threshold=3))
    for _ in range(3):
        cb.record(success=False, error_class=ErrorClass.HTTP_STATUS)
    assert cb.state is CircuitState.OPEN
    assert not cb.allow()


def test_half_open_after_reset_then_closes_on_success():
    clock = ManualClock()
    cb = CircuitBreaker(config=CircuitConfig(failure_threshold=2, reset_seconds=5), clock=clock)
    cb.record(success=False, error_class=ErrorClass.CONNECT)
    cb.record(success=False, error_class=ErrorClass.CONNECT)
    assert cb.state is CircuitState.OPEN
    assert not cb.allow()  # within reset window
    clock.advance(5)
    assert cb.allow()  # transitions to HALF_OPEN, admits a probe
    assert cb.state is CircuitState.HALF_OPEN
    cb.record(success=True)
    assert cb.state is CircuitState.CLOSED


def test_auth_errors_do_not_open_by_default():
    cb = CircuitBreaker(config=CircuitConfig(failure_threshold=2, count_auth_as_failure=False))
    cb.record(success=False, error_class=ErrorClass.AUTH)
    cb.record(success=False, error_class=ErrorClass.AUTH)
    assert cb.state is CircuitState.CLOSED


def test_throttle_counts_as_failure_by_default():
    cb = CircuitBreaker(config=CircuitConfig(failure_threshold=2))
    cb.record(success=False, error_class=ErrorClass.THROTTLE)
    cb.record(success=False, error_class=ErrorClass.THROTTLE)
    assert cb.state is CircuitState.OPEN


def test_success_resets_consecutive():
    cb = CircuitBreaker(config=CircuitConfig(failure_threshold=3))
    cb.record(success=False, error_class=ErrorClass.CONNECT)
    cb.record(success=False, error_class=ErrorClass.CONNECT)
    cb.record(success=True)
    cb.record(success=False, error_class=ErrorClass.CONNECT)
    assert cb.state is CircuitState.CLOSED
