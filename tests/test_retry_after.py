"""Tests for Retry-After and rate-limit header parsing (brief §19, §36)."""

from __future__ import annotations

from goodput.retry_after import parse_rate_limit_headers, parse_retry_after


def test_retry_after_delta_seconds():
    assert parse_retry_after("120") == 120.0
    assert parse_retry_after("0") == 0.0


def test_retry_after_negative_rejected():
    assert parse_retry_after("-5") is None


def test_retry_after_malformed():
    assert parse_retry_after("soon") is None
    assert parse_retry_after("") is None
    assert parse_retry_after(None) is None


def test_retry_after_http_date():
    # Fri, 31 Dec 1999 23:59:59 GMT → epoch 946684799
    delay = parse_retry_after("Fri, 31 Dec 1999 23:59:59 GMT", now_epoch=946684799 - 60)
    assert delay is not None
    assert 59 <= delay <= 61


def test_retry_after_http_date_in_past_is_zero():
    delay = parse_retry_after("Fri, 31 Dec 1999 23:59:59 GMT", now_epoch=946684799 + 100)
    assert delay == 0.0


def test_ietf_rate_limit_headers():
    info = parse_rate_limit_headers(
        {"RateLimit-Limit": "100", "RateLimit-Remaining": "0", "RateLimit-Reset": "30"}
    )
    assert info is not None
    assert info.limit == 100
    assert info.remaining == 0
    assert info.exhausted
    assert info.reset_seconds == 30
    assert info.source == "ietf"


def test_legacy_x_rate_limit_headers():
    info = parse_rate_limit_headers(
        {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "5"}
    )
    assert info is not None
    assert info.remaining == 5
    assert not info.exhausted
    assert info.source == "legacy"


def test_legacy_reset_as_epoch():
    info = parse_rate_limit_headers(
        {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "2000000000"},
        now_epoch=1999999900,
    )
    assert info is not None
    assert info.reset_seconds == 100


def test_no_rate_limit_headers():
    assert parse_rate_limit_headers({"Content-Type": "application/json"}) is None
