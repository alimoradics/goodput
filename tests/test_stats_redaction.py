"""Tests for streaming statistics and secret redaction (brief §24, §27, §36)."""

from __future__ import annotations

from goodput.redaction import REDACTED, Redactor
from goodput.stats import EwmaRate, LogHistogram, RollingWindow


def test_histogram_percentiles_approximate():
    hist = LogHistogram(resolution=30)
    for v in range(1, 1001):
        hist.add(v / 1000.0)  # 0.001 .. 1.0 seconds
    p50 = hist.quantile(0.5)
    # Median ~0.5s; allow generous bucket error.
    assert 0.4 <= p50 <= 0.6
    assert hist.count == 1000


def test_histogram_empty():
    assert LogHistogram().quantile(0.5) == 0.0


def test_histogram_bounded_memory():
    """Memory stays bounded regardless of sample count (brief §27)."""
    hist = LogHistogram()
    for i in range(100_000):
        hist.add((i % 100) / 100.0)
    # Far fewer buckets than samples.
    assert len(hist._buckets) < 500
    assert hist.count == 100_000


def test_ewma_rate():
    r = EwmaRate(alpha=0.5)
    r.update(10, 1.0)  # 10/s
    assert r.value == 10
    r.update(20, 1.0)  # 20/s, smoothed
    assert 10 < r.value < 20


def test_rolling_window_evicts():
    w = RollingWindow(window=10.0)
    for t in range(20):
        w.add(float(t))
    # At t=19, window covers (9, 19] → ~10 events.
    rate = w.rate(19.0)
    assert 0.9 <= rate <= 1.1


def test_rolling_window_bounded():
    w = RollingWindow(window=1000.0, max_events=100)
    for t in range(500):
        w.add(float(t))
    assert w.dropped == 400


def test_redact_headers():
    r = Redactor()
    out = r.headers({"Authorization": "Bearer xyz", "Content-Type": "json"})
    assert out["Authorization"] == REDACTED
    assert out["Content-Type"] == "json"


def test_redact_custom_substring():
    r = Redactor(sensitive_substrings=["session"])
    out = r.headers({"X-Session-Id": "secret"})
    assert out["X-Session-Id"] == REDACTED


def test_redact_nested_json():
    r = Redactor()
    out = r.value({"user": "alice", "password": "hunter2", "nested": {"api_key": "k"}})
    assert out["user"] == "alice"
    assert out["password"] == REDACTED
    assert out["nested"]["api_key"] == REDACTED


def test_redact_url_credentials():
    r = Redactor()
    assert r.url("https://user:pass@host/path") == f"https://{REDACTED}@host/path"
    assert r.url("https://host/path") == "https://host/path"
