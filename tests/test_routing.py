"""Tests for routing: selectors, health, quarantine, scope (brief §11, §12, §13, §20)."""

from __future__ import annotations

from goodput.clock import ManualClock
from goodput.config import ThrottleScopeMode
from goodput.control_mode import fixed
from goodput.models import ErrorClass, Request
from goodput.routing.health import RouteHealthTracker
from goodput.routing.route import Route, RoutePool
from goodput.routing.selector import (
    LeastInFlightSelector,
    RoundRobinSelector,
    WeightedRandomSelector,
)
from goodput.scope import make_scope_resolver


def _routes():
    return [Route(id="a", weight=1.0), Route(id="b", weight=3.0)]


def test_weighted_selector_respects_weights():
    sel = WeightedRandomSelector()
    health = RouteHealthTracker()
    routes = _routes()
    # rng just below b's share boundary picks a; above picks b.
    # total weight = 4; a covers [0,1), b covers [1,4).
    assert sel.select(routes, health=health, rng=0.1).id == "a"
    assert sel.select(routes, health=health, rng=0.5).id == "b"


def test_round_robin_rotates():
    sel = RoundRobinSelector()
    health = RouteHealthTracker()
    routes = _routes()
    picks = [sel.select(routes, health=health).id for _ in range(4)]
    assert picks == ["a", "b", "a", "b"]


def test_least_in_flight():
    sel = LeastInFlightSelector()
    health = RouteHealthTracker()
    routes = _routes()
    health.on_start("a")
    health.on_start("a")
    assert sel.select(routes, health=health).id == "b"


def test_quarantine_after_route_attributable_failures():
    clock = ManualClock()
    tracker = RouteHealthTracker(clock=clock, quarantine_threshold=3, quarantine_seconds=5)
    for _ in range(3):
        tracker.record("a", success=False, error_class=ErrorClass.CONNECT)
    assert "a" in tracker.quarantined_routes()
    assert not tracker.is_available("a")
    clock.advance(5)
    assert tracker.is_available("a")  # recovery probe allowed


def test_origin_failures_do_not_quarantine_route():
    """brief §20: don't penalize a route for a target-wide (HTTP) outage."""
    tracker = RouteHealthTracker(quarantine_threshold=3)
    for _ in range(10):
        tracker.record("a", success=False, error_class=ErrorClass.HTTP_STATUS)
    assert "a" not in tracker.quarantined_routes()


def test_proxy_error_does_not_block_other_routes():
    sel = WeightedRandomSelector()
    clock = ManualClock()
    tracker = RouteHealthTracker(clock=clock, quarantine_threshold=2)
    routes = _routes()
    for _ in range(2):
        tracker.record("a", success=False, error_class=ErrorClass.PROXY)
    # a quarantined, b still selectable.
    selected = sel.select(routes, health=tracker, rng=0.0)
    assert selected.id == "b"


def test_scope_shared_single_key():
    resolver = make_scope_resolver(ThrottleScopeMode.SHARED)
    r1 = resolver(Request("GET", "http://a"), Route(id="x"))
    r2 = resolver(Request("GET", "http://b"), Route(id="y"))
    assert r1 == r2 == "shared"


def test_scope_isolated_distinct_keys():
    """ISOLATED_FOR_TEST keeps per-route/cred/IP state separate (brief §13)."""
    resolver = make_scope_resolver(ThrottleScopeMode.ISOLATED_FOR_TEST)
    k1 = resolver(Request("GET", "http://a"), Route(id="x", local_address="10.0.0.1"))
    k2 = resolver(Request("GET", "http://a"), Route(id="y", local_address="10.0.0.2"))
    assert k1 != k2


def test_scope_declared_per_origin():
    resolver = make_scope_resolver(ThrottleScopeMode.DECLARED)
    k1 = resolver(Request("GET", "https://api.example.com/x"), Route(id="x"))
    k2 = resolver(Request("GET", "https://api.example.com/y"), Route(id="y"))
    assert k1 == k2 == "origin=api.example.com"


def test_route_pool_required_active_fixed():
    pool = RoutePool(
        routes=[Route(id="a"), Route(id="b"), Route(id="c")],
        active_count=fixed(2, name="active_route_count"),
    )
    assert pool.required_active == 2


def test_route_pool_rejects_duplicate_ids():
    import pytest

    with pytest.raises(ValueError):
        RoutePool(routes=[Route(id="a"), Route(id="a")], active_count=fixed(1))
