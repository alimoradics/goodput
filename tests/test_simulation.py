"""Deterministic controller simulations (brief §37).

These drive the AIMD controller against a simulated server through closed-loop
samples (not the full engine) so we can assert convergence/recovery behavior
deterministically:

* the controller raises concurrency toward a healthy server's capacity;
* it backs off when capacity suddenly drops;
* it recovers when capacity is restored.

We model the feedback loop explicitly: latency rises once concurrency exceeds the
server's capacity, which the controller observes as congestion.
"""

from __future__ import annotations

from goodput.control.aimd import AIMDController
from goodput.control.base import Sample
from goodput.control_mode import bounded_adaptive


def _latency_for(concurrency: float, capacity: float, base=0.01, per=0.02) -> float:
    overflow = max(0.0, concurrency - capacity)
    return base + overflow * per


def _simulate(capacity_schedule, *, steps_per_phase=40):
    """Run the AIMD loop across a schedule of (capacity, steps) phases."""
    ctrl = AIMDController(additive_increase=1.0, multiplicative_decrease=0.7,
                          decrease_cooldown=0.0)
    knob = bounded_adaptive(minimum=1.0, maximum=200.0, initial=5.0, name="c")
    history = []
    t = 0.0
    for capacity, steps in capacity_schedule:
        for _ in range(steps):
            t += 1.0
            conc = knob.current()
            latency = _latency_for(conc, capacity)
            # error/throttle stay 0; congestion is signaled purely via latency.
            sample = Sample(
                timestamp=t,
                goodput=min(conc, capacity),
                p50_latency=0.01,  # baseline stays low
                p95_latency=latency,
                min_latency=0.01,
            )
            knob, _ = ctrl.decide(knob, sample)
            history.append(knob.current())
    return history


def test_converges_near_capacity():
    history = _simulate([(20.0, 80)])
    final = history[-1]
    # Should settle in a band around the capacity (AIMD sawtooth).
    assert 10.0 <= final <= 40.0
    # And should have grown well past the initial 5.
    assert max(history) > 15.0


def test_backs_off_on_capacity_drop():
    history = _simulate([(40.0, 60), (8.0, 60)])
    # Concurrency during the high-capacity phase should exceed the low-capacity
    # steady state after the drop.
    high_phase_peak = max(history[:60])
    low_phase_final = history[-1]
    assert low_phase_final < high_phase_peak


def test_recovers_after_capacity_restored():
    history = _simulate([(40.0, 50), (5.0, 50), (40.0, 50)])
    drop_phase = history[50:100]
    recovery_phase = history[100:]
    assert max(recovery_phase) > min(drop_phase)


def test_no_oscillation_to_zero():
    """Concurrency must never collapse to zero / below the minimum (brief §10)."""
    history = _simulate([(3.0, 100)])
    assert min(history) >= 1.0
