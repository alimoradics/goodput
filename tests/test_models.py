"""Tests for core models — logical-request vs attempt accounting (brief §18, §43)."""

from __future__ import annotations

from goodput.models import AttemptRecord, LogicalResult, Outcome, Request


def test_idempotency_inference():
    assert Request("GET", "http://x").is_idempotent()
    assert Request("PUT", "http://x").is_idempotent()
    assert not Request("POST", "http://x").is_idempotent()
    # Explicit override wins.
    assert Request("POST", "http://x", idempotent=True).is_idempotent()
    assert not Request("GET", "http://x", idempotent=False).is_idempotent()


def test_one_success_after_four_failures_accounting():
    """brief §18: 1 success, 5 attempts, 4 retries."""
    attempts = [
        AttemptRecord(attempt_number=i, route_id="r", status_code=(500 if i < 5 else 200))
        for i in range(1, 6)
    ]
    result = LogicalResult(
        logical_id="lr-1",
        outcome=Outcome.SUCCESS,
        attempts=attempts,
        final_status=200,
    )
    assert result.succeeded
    assert result.attempt_count == 5
    assert result.retry_count == 4


def test_routes_and_ips_attempted_dedup():
    attempts = [
        AttemptRecord(attempt_number=1, route_id="a", source_ip="10.0.0.1"),
        AttemptRecord(attempt_number=2, route_id="b", source_ip="10.0.0.1"),
        AttemptRecord(attempt_number=3, route_id="a", source_ip="10.0.0.2"),
    ]
    result = LogicalResult(logical_id="x", outcome=Outcome.FAILURE, attempts=attempts)
    assert result.routes_attempted == ("a", "b")
    assert result.source_ips_attempted == ("10.0.0.1", "10.0.0.2")


def test_attempt_duration():
    a = AttemptRecord(attempt_number=1, started_at=1.0, finished_at=1.5)
    assert a.duration == 0.5
    b = AttemptRecord(attempt_number=1, started_at=1.0)
    assert b.duration is None
