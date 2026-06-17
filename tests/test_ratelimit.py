"""Tests for token-bucket rate limiting and scoped isolation (brief §13, §19)."""

from __future__ import annotations

import pytest

from goodput.clock import ManualClock
from goodput.ratelimit import ScopedRateLimiter, TokenBucket


def test_token_bucket_initial_burst():
    clock = ManualClock()
    bucket = TokenBucket(rate=10, capacity=5, clock=clock)
    # Capacity tokens available immediately.
    for _ in range(5):
        assert bucket.try_acquire()
    assert not bucket.try_acquire()


def test_token_bucket_refills_over_time():
    clock = ManualClock()
    bucket = TokenBucket(rate=10, capacity=5, clock=clock)
    for _ in range(5):
        bucket.try_acquire()
    clock.advance(0.5)  # 0.5s * 10/s = 5 tokens
    assert bucket.try_acquire()


def test_unpaced_bucket_always_acquires():
    bucket = TokenBucket(rate=None, capacity=1)
    for _ in range(1000):
        assert bucket.try_acquire()


@pytest.mark.anyio
async def test_acquire_waits(anyio_backend):
    clock = ManualClock()
    bucket = TokenBucket(rate=10, capacity=1, clock=clock)
    assert bucket.try_acquire()  # drain
    # Now an async acquire must wait ~0.1s; ManualClock advances virtual time.
    wait = await bucket.acquire(1.0)
    assert wait > 0


def test_scoped_isolation_independent_buckets():
    """ISOLATED_FOR_TEST: distinct keys get independent limiter state (brief §13)."""
    clock = ManualClock()
    limiter = ScopedRateLimiter(rate=1, capacity=1, clock=clock)
    # Drain key "a"; key "b" must be unaffected.
    assert limiter.bucket("a").try_acquire()
    assert not limiter.bucket("a").try_acquire()
    assert limiter.bucket("b").try_acquire()


def test_set_rate_runtime_update():
    clock = ManualClock()
    bucket = TokenBucket(rate=1, capacity=1, clock=clock)
    bucket.set_rate(100, capacity=100)
    assert bucket.rate == 100
    assert bucket.capacity == 100
