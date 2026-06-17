"""Tests for adaptive controllers (brief §10, §37).

Controllers must: increase concurrency when healthy, back off on congestion /
throttling, respect authority (never change FIXED), and stay within bounds.
"""

from __future__ import annotations

from goodput.control.aimd import AIMDController
from goodput.control.base import Sample
from goodput.control.goodput import GoodputController
from goodput.control.gradient import GradientController
from goodput.control_mode import bounded_adaptive, fixed


def healthy_sample(t=1.0, latency=0.01):
    return Sample(timestamp=t, goodput=100, p50_latency=latency, p95_latency=latency,
                  min_latency=latency, error_ratio=0.0, throttle_ratio=0.0)


def congested_sample(t=1.0):
    return Sample(timestamp=t, goodput=10, p50_latency=0.5, p95_latency=2.0,
                  min_latency=0.01, error_ratio=0.0, throttle_ratio=0.0)


def throttled_sample(t=1.0):
    return Sample(timestamp=t, goodput=10, p50_latency=0.01, p95_latency=0.01,
                  min_latency=0.01, throttle_ratio=0.5)


def test_aimd_increases_when_healthy():
    ctrl = AIMDController(additive_increase=2.0)
    knob = bounded_adaptive(minimum=1.0, maximum=100.0, initial=10.0, name="c")
    # Seed min latency.
    knob, _ = ctrl.decide(knob, healthy_sample())
    new, decision = ctrl.decide(knob, healthy_sample(t=2.0))
    assert decision.accepted
    assert new.current() > 10.0


def test_aimd_backs_off_on_congestion():
    ctrl = AIMDController(multiplicative_decrease=0.5)
    knob = bounded_adaptive(minimum=1.0, maximum=100.0, initial=20.0, name="c")
    knob, _ = ctrl.decide(knob, healthy_sample())  # establish baseline latency
    new, decision = ctrl.decide(knob, congested_sample(t=2.0))
    assert decision.accepted
    assert new.current() < 20.0
    assert "congestion" in decision.reason


def test_aimd_backs_off_on_throttle():
    ctrl = AIMDController()
    knob = bounded_adaptive(minimum=1.0, maximum=100.0, initial=20.0, name="c")
    new, decision = ctrl.decide(knob, throttled_sample())
    assert new.current() < 20.0
    assert "throttle" in decision.reason


def test_controller_cannot_change_fixed():
    """Authority: even a controller proposal cannot move a FIXED knob (brief §5)."""
    ctrl = AIMDController()
    knob = fixed(10.0, name="c")
    new, decision = ctrl.decide(knob, throttled_sample())
    assert not decision.accepted
    assert new.current() == 10.0


def test_controller_respects_bounds():
    ctrl = AIMDController(additive_increase=1000.0)
    knob = bounded_adaptive(minimum=1.0, maximum=50.0, initial=49.0, name="c")
    knob, _ = ctrl.decide(knob, healthy_sample())
    new, _ = ctrl.decide(knob, healthy_sample(t=2.0))
    assert new.current() <= 50.0


def test_aimd_cooldown_after_decrease():
    ctrl = AIMDController(decrease_cooldown=5.0)
    knob = bounded_adaptive(minimum=1.0, maximum=100.0, initial=20.0, name="c")
    knob, _ = ctrl.decide(knob, healthy_sample())
    knob, dec1 = ctrl.decide(knob, congested_sample(t=2.0))  # decrease
    # Immediately healthy again, but within cooldown → should hold, not probe up.
    before = knob.current()
    knob, dec2 = ctrl.decide(knob, healthy_sample(t=2.5))
    assert knob.current() == before
    assert "cooldown" in dec2.reason


def test_gradient_backs_off_when_latency_rises():
    ctrl = GradientController()
    knob = bounded_adaptive(minimum=1.0, maximum=100.0, initial=30.0, name="c")
    # Establish min latency low; capture the value before congestion.
    knob, _ = ctrl.decide(knob, healthy_sample(latency=0.01))
    before = knob.current()
    # Sustained high latency (20x baseline). The gradient is intentionally
    # smoothed, so feed several samples — concurrency should trend down.
    for t in range(2, 8):
        knob, decision = ctrl.decide(knob, Sample(
            timestamp=float(t), goodput=10, p50_latency=0.2, p95_latency=0.2,
            min_latency=0.01))
    assert knob.current() < before


def test_decision_is_auditable():
    ctrl = AIMDController()
    knob = bounded_adaptive(minimum=1.0, maximum=100.0, initial=10.0, name="conc")
    _, decision = ctrl.decide(knob, throttled_sample())
    d = decision.to_dict()
    assert d["variable"] == "conc"
    assert "previous" in d and "new" in d
    assert d["expected_effect"]
    assert d["mode"] == "BOUNDED_ADAPTIVE"


# -- GoodputController (the default) ------------------------------------------


def goodput_sample(t: float, goodput: float, *, throttle: float = 0.0,
                   error: float = 0.0) -> Sample:
    return Sample(timestamp=t, goodput=goodput, throttle_ratio=throttle,
                  error_ratio=error)


def test_goodput_climbs_while_goodput_rising():
    """The default controller raises concurrency while goodput keeps improving."""
    ctrl = GoodputController()
    knob = bounded_adaptive(minimum=1.0, maximum=200.0, initial=10.0, name="c")
    knob, _ = ctrl.decide(knob, goodput_sample(1.0, 50.0))  # bootstrap probe up
    start = knob.current()
    # Goodput keeps rising → concurrency keeps climbing.
    for i, gp in enumerate([80.0, 120.0, 160.0], start=2):
        knob, decision = ctrl.decide(knob, goodput_sample(float(i), gp))
        assert decision.accepted
    assert knob.current() > start


def test_goodput_backs_off_on_throttle():
    """A genuine throttle signal (429) triggers multiplicative backoff."""
    ctrl = GoodputController()
    knob = bounded_adaptive(minimum=1.0, maximum=200.0, initial=40.0, name="c")
    new, decision = ctrl.decide(knob, goodput_sample(1.0, 30.0, throttle=0.2))
    assert new.current() < 40.0
    assert "throttle" in decision.reason


def test_goodput_ignores_application_errors():
    """404-style errors (high error_ratio, no throttle) must NOT cause backoff.

    Random-ID benchmarks produce many 404s; the optimizer must keep maximizing
    successful goodput rather than strangling concurrency on non-overload errors.
    """
    ctrl = GoodputController()
    knob = bounded_adaptive(minimum=1.0, maximum=200.0, initial=10.0, name="c")
    knob, _ = ctrl.decide(knob, goodput_sample(1.0, 50.0, error=0.6))
    before = knob.current()
    # Goodput still rising despite high (404) error ratio → keep climbing.
    new, decision = ctrl.decide(knob, goodput_sample(2.0, 90.0, error=0.6))
    assert new.current() > before
    assert "throttle" not in decision.reason


def test_goodput_reverses_when_goodput_drops():
    """If a concurrency increase reduces goodput, the controller reverses."""
    ctrl = GoodputController()
    knob = bounded_adaptive(minimum=1.0, maximum=200.0, initial=50.0, name="c")
    knob, _ = ctrl.decide(knob, goodput_sample(1.0, 100.0))  # bootstrap up
    peak = knob.current()
    # Goodput now falls → controller should step back below the probed peak.
    knob, _ = ctrl.decide(knob, goodput_sample(2.0, 60.0))
    knob, _ = ctrl.decide(knob, goodput_sample(3.0, 55.0))
    assert knob.current() < peak


def test_goodput_respects_authority_and_bounds():
    ctrl = GoodputController(growth=10.0)
    fixed_knob = fixed(10.0, name="c")
    new, decision = ctrl.decide(fixed_knob, goodput_sample(1.0, 50.0))
    assert not decision.accepted
    assert new.current() == 10.0
    # Bounds are never exceeded even with an aggressive growth factor.
    bounded = bounded_adaptive(minimum=1.0, maximum=20.0, initial=18.0, name="c")
    bounded, _ = ctrl.decide(bounded, goodput_sample(1.0, 50.0))
    bounded, _ = ctrl.decide(bounded, goodput_sample(2.0, 99.0))
    assert bounded.current() <= 20.0



