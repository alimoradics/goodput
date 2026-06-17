"""Tests for retry policy: idempotency safety, budgets, deadlines (brief §18)."""

from __future__ import annotations

from goodput.classify import Classifiers, ResponseView
from goodput.models import Request
from goodput.retry import RetryBudget, RetryPolicy, decide_retry


def _classification(status, retryable=True):
    return Classifiers.default().classify(
        ResponseView(status_code=status, headers={}, elapsed=0.01)
    )


def test_non_idempotent_not_retried_by_default():
    req = Request("POST", "http://x")
    decision = decide_retry(
        request=req,
        classification=_classification(500),
        attempt_number=1,
        policy=RetryPolicy(),
        budget=None,
        rng=0.5,
    )
    assert not decision.should_retry
    assert "non-idempotent" in decision.reason


def test_non_idempotent_retried_when_explicitly_allowed():
    req = Request("POST", "http://x")
    decision = decide_retry(
        request=req,
        classification=_classification(500),
        attempt_number=1,
        policy=RetryPolicy(retry_non_idempotent=True),
        budget=None,
        rng=0.5,
    )
    assert decision.should_retry


def test_idempotent_get_is_retried():
    req = Request("GET", "http://x")
    decision = decide_retry(
        request=req,
        classification=_classification(500),
        attempt_number=1,
        policy=RetryPolicy(),
        budget=None,
        rng=0.5,
    )
    assert decision.should_retry


def test_max_attempts_stops_retry():
    req = Request("GET", "http://x")
    decision = decide_retry(
        request=req,
        classification=_classification(500),
        attempt_number=3,
        policy=RetryPolicy(max_attempts=3),
        budget=None,
        rng=0.5,
    )
    assert not decision.should_retry
    assert "max_attempts" in decision.reason


def test_non_retryable_not_retried():
    req = Request("GET", "http://x")
    decision = decide_retry(
        request=req,
        classification=_classification(400),
        attempt_number=1,
        policy=RetryPolicy(),
        budget=None,
        rng=0.5,
    )
    assert not decision.should_retry


def test_retry_budget_exhaustion_blocks_retry():
    req = Request("GET", "http://x")
    budget = RetryBudget(ratio=0.0)
    # Drain the baseline tokens.
    while budget.try_consume():
        pass
    decision = decide_retry(
        request=req,
        classification=_classification(500),
        attempt_number=1,
        policy=RetryPolicy(),
        budget=budget,
        rng=0.5,
    )
    assert not decision.should_retry
    assert "budget" in decision.reason


def test_retry_after_overrides_backoff():
    req = Request("GET", "http://x")
    classification = Classifiers.default().classify(
        ResponseView(status_code=429, headers={"Retry-After": "10"}, elapsed=0.01)
    )
    decision = decide_retry(
        request=req,
        classification=classification,
        attempt_number=1,
        policy=RetryPolicy(base_backoff=0.1, jitter=False),
        budget=None,
        rng=1.0,
    )
    assert decision.should_retry
    assert decision.delay >= 10


def test_retry_blocked_when_exceeds_deadline():
    req = Request("GET", "http://x")
    decision = decide_retry(
        request=req,
        classification=_classification(500),
        attempt_number=1,
        policy=RetryPolicy(base_backoff=5.0, jitter=False),
        budget=None,
        rng=1.0,
        now_remaining_deadline=1.0,
    )
    assert not decision.should_retry
    assert "deadline" in decision.reason


def test_backoff_is_exponential():
    policy = RetryPolicy(base_backoff=1.0, multiplier=2.0, jitter=False)
    assert policy.backoff_for(1, rng=1.0) == 1.0
    assert policy.backoff_for(2, rng=1.0) == 2.0
    assert policy.backoff_for(3, rng=1.0) == 4.0


def test_backoff_capped():
    policy = RetryPolicy(base_backoff=1.0, multiplier=10.0, max_backoff=5.0, jitter=False)
    assert policy.backoff_for(5, rng=1.0) == 5.0
