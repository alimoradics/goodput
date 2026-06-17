"""AIMD concurrency controller (brief §10).

Additive-Increase/Multiplicative-Decrease — the TCP-congestion-control classic,
adapted for request concurrency (cf. Netflix concurrency-limits). While the
system is healthy (low error/throttle, latency near baseline) it *adds* a small
amount of concurrency each interval (probe up). On a congestion signal (throttle,
elevated error ratio, or latency inflation versus the observed minimum) it
*multiplies* concurrency down sharply.

Anti-oscillation safeguards (brief §10):

* a cooldown after any decrease prevents immediately probing back up;
* latency is compared to a tracked minimum (Vegas-style), not an absolute, so a
  uniformly-slow target is not mistaken for congestion;
* single-sample outliers are damped because the engine feeds windowed samples.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..control_mode import Controlled
from .base import Decision, Sample, make_decision


@dataclass
class AIMDController:
    """Additive-increase / multiplicative-decrease concurrency controller."""

    name: str = "aimd"
    additive_increase: float = 1.0
    multiplicative_decrease: float = 0.5
    latency_inflation_threshold: float = 2.0
    """Trip if p95 latency exceeds this multiple of the observed minimum."""
    error_threshold: float = 0.1
    throttle_threshold: float = 0.02
    decrease_cooldown: float = 1.0
    """Seconds to wait after a decrease before probing up again."""
    _min_latency: float = field(default=0.0, repr=False)
    _last_decrease_at: float | None = field(default=None, repr=False)

    def _update_min_latency(self, sample: Sample) -> None:
        # Track the lowest observed latency (Vegas-style baseline) with a slow
        # upward drift so the baseline recovers if the network genuinely changes.
        observed = sample.min_latency or sample.p50_latency
        if observed <= 0:
            return
        if self._min_latency == 0.0 or observed < self._min_latency:
            self._min_latency = observed
        else:
            # Drift the baseline up very slowly so a permanently-slower network
            # is not treated as congestion forever.
            self._min_latency *= 1.01

    def _congested(self, sample: Sample) -> tuple[bool, str]:
        if sample.throttle_ratio > self.throttle_threshold:
            return True, f"throttle_ratio {sample.throttle_ratio:.3f} > {self.throttle_threshold}"
        if sample.error_ratio > self.error_threshold:
            return True, f"error_ratio {sample.error_ratio:.3f} > {self.error_threshold}"
        if (
            self._min_latency > 0
            and sample.p95_latency > self._min_latency * self.latency_inflation_threshold
        ):
            return True, (
                f"p95 {sample.p95_latency:.3f}s > {self.latency_inflation_threshold}x "
                f"min {self._min_latency:.3f}s"
            )
        return False, ""

    def decide(
        self, knob: Controlled[float], sample: Sample
    ) -> tuple[Controlled[float], Decision]:
        self._update_min_latency(sample)
        current = knob.current() or 1.0

        congested, why = self._congested(sample)
        if congested:
            proposed = max(1.0, current * self.multiplicative_decrease)
            self._last_decrease_at = sample.timestamp
            return make_decision(
                knob,
                sample,
                proposed,
                reason=f"congestion: {why}",
                expected_effect="reduce load to relieve congestion / throttling",
                confidence=0.9,
            )

        # Respect cooldown after a decrease before probing up again.
        if (
            self._last_decrease_at is not None
            and sample.timestamp - self._last_decrease_at < self.decrease_cooldown
        ):
            new_knob, decision = make_decision(
                knob,
                sample,
                current,
                reason="in post-decrease cooldown; holding",
                expected_effect="stabilize after backoff",
                confidence=0.8,
            )
            return new_knob, decision

        proposed = current + self.additive_increase
        return make_decision(
            knob,
            sample,
            proposed,
            reason="healthy; additive probe up",
            expected_effect="increase goodput by raising concurrency",
            confidence=0.7,
        )
