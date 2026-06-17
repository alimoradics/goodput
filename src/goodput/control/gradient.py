"""Gradient concurrency controller (brief §10).

A gradient controller (cf. Netflix concurrency-limits Gradient2 / Envoy adaptive
concurrency) tracks the ratio of a baseline (minimum) latency to the current
latency. When current latency rises above the minimum, the gradient
``min/current`` drops below 1 and concurrency is scaled down proportionally;
when latency is near the minimum the gradient is ~1 and a small headroom term
lets concurrency grow. This reacts more smoothly than AIMD's hard halving.

    limit_next = limit * gradient + queue_headroom

where ``gradient`` is clamped to ``[0.5, 1.0]`` to bound per-step change.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..control_mode import Controlled
from .base import Decision, Sample, make_decision


@dataclass
class GradientController:
    """Latency-gradient concurrency controller."""

    name: str = "gradient"
    smoothing: float = 0.2
    """EWMA factor for the gradient (damps oscillation)."""
    rtt_tolerance: float = 1.5
    """Treat latency within this multiple of the minimum as 'no queueing'."""
    headroom_factor: float = 0.5
    throttle_floor: float = 0.02
    _min_latency: float = field(default=0.0, repr=False)
    _smoothed_gradient: float = field(default=1.0, repr=False)

    def decide(
        self, knob: Controlled[float], sample: Sample
    ) -> tuple[Controlled[float], Decision]:
        current = knob.current() or 1.0
        observed = sample.p50_latency or sample.min_latency
        if observed <= 0:
            # No latency signal; hold.
            return make_decision(
                knob, sample, current,
                reason="no latency signal; holding",
                expected_effect="await measurable latency",
                confidence=0.3,
            )

        if self._min_latency == 0.0 or observed < self._min_latency:
            self._min_latency = observed

        # Throttling is an explicit overload signal regardless of latency.
        if sample.throttle_ratio > self.throttle_floor:
            proposed = max(1.0, current * 0.5)
            return make_decision(
                knob, sample, proposed,
                reason=f"throttle_ratio {sample.throttle_ratio:.3f}; multiplicative backoff",
                expected_effect="relieve server-side throttling",
                confidence=0.9,
            )

        # gradient = tolerated_min / current_latency, clamped to [0.5, 1.0].
        tolerated = self._min_latency * self.rtt_tolerance
        gradient = max(0.5, min(1.0, tolerated / observed))
        self._smoothed_gradient = (
            self.smoothing * gradient + (1 - self.smoothing) * self._smoothed_gradient
        )

        headroom = self.headroom_factor * math.sqrt(max(1.0, current))
        proposed = current * self._smoothed_gradient + headroom

        return make_decision(
            knob, sample, proposed,
            reason=(
                f"gradient={self._smoothed_gradient:.3f} "
                f"(min={self._min_latency:.3f}s, cur={observed:.3f}s)"
            ),
            expected_effect="track concurrency to the latency knee",
            confidence=0.75,
        )
