"""Tests for success/throttle/error classification (brief §14, §36)."""

from __future__ import annotations

from goodput.classify import Classifiers, ResponseView
from goodput.models import ErrorClass, Outcome


def view(status=None, headers=None, error_class=ErrorClass.NONE):
    return ResponseView(
        status_code=status,
        headers=headers or {},
        elapsed=0.01,
        error_class=error_class,
    )


def test_2xx_is_success():
    c = Classifiers.default()
    assert c.classify(view(200)).outcome is Outcome.SUCCESS
    assert c.classify(view(204)).outcome is Outcome.SUCCESS


def test_429_is_throttle():
    c = Classifiers.default()
    result = c.classify(view(429, {"Retry-After": "5"}))
    assert result.outcome is Outcome.THROTTLED
    assert result.throttle is not None
    assert result.throttle.retry_after == 5
    assert result.retryable


def test_503_with_retry_after_is_throttle():
    c = Classifiers.default()
    result = c.classify(view(503, {"Retry-After": "2"}))
    assert result.outcome is Outcome.THROTTLED


def test_500_is_retryable_failure():
    c = Classifiers.default()
    result = c.classify(view(500))
    assert result.outcome is Outcome.FAILURE
    assert result.error_class is ErrorClass.HTTP_STATUS
    assert result.retryable


def test_400_is_non_retryable():
    c = Classifiers.default()
    result = c.classify(view(400))
    assert result.outcome is Outcome.FAILURE
    assert not result.retryable


def test_401_is_auth_non_retryable():
    c = Classifiers.default()
    result = c.classify(view(401))
    assert result.error_class is ErrorClass.AUTH
    assert not result.retryable


def test_transport_error_classified_retryable():
    c = Classifiers.default()
    result = c.classify(view(None, error_class=ErrorClass.CONNECT))
    assert result.outcome is Outcome.FAILURE
    assert result.retryable


def test_custom_ok_statuses():
    c = Classifiers.build(ok_statuses=[200, 418])
    assert c.classify(view(418)).outcome is Outcome.SUCCESS
    assert c.classify(view(201)).outcome is Outcome.FAILURE


def test_ratelimit_exhausted_is_throttle():
    c = Classifiers.default()
    result = c.classify(view(200, {"RateLimit-Remaining": "0", "RateLimit-Limit": "100"}))
    # remaining=0 → throttle even though status is 200
    assert result.outcome is Outcome.THROTTLED
