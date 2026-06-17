"""Goodput-seeking concurrency controller (brief section 1, section 10).

This is the **default** controller, and unlike latency-baseline controllers
(AIMD, Gradient) it optimizes the project's actual objective directly: it
hill-climbs the *measured successful-goodput* signal (successful logical
requests per second over a rolling window) rather than inferring overload from
absolute latency thresholds.

Why a dedicated controller is the default
-----------------------------------------
The brief's reason for existing is to *maximize sustainable successful goodput*.
Latency-baseline controllers compare current latency to a tracked minimum; on
real, variable-latency third-party APIs the minimum is set by a single
lucky-fast response, so ordinary latency variance is misread as "congestion" and
concurrency is throttled down -- collapsing goodput. Worse, when a workload
contains expected non-overload failures (e.g. random IDs returning 404s), an
error-ratio backoff would also strangle throughput for no reason.

This controller avoids both traps and, crucially, **settles** instead of
thrashing:

* It climbs concurrency while goodput keeps rising (slow-start sized), so it
  converges quickly toward the server's saturation point.
* The only hard backoff signal is server-issued throttling (HTTP 429 /
  Retry-After), surfaced as ``sample.throttle_ratio``. Application errors such as
  404 reduce goodput on their own and are therefore accounted for implicitly by
  the goodput signal; they never trigger a manual backoff.
* On a throttle it does a TCP-style multiplicative decrease **and remembers the
  concurrency that triggered throttling as a ceiling** (cf. ``ssthresh``). After
  a short cooldown it climbs back only to just below that ceiling and holds
  there -- so it does not oscillate in and out of the throttled regime, which is
  what otherwise destroys goodput (every throttle costs a Retry-After wait).

The result: with **no configuration at all**, the engine raises concurrency to
the highest level the target sustains without throttling and stays there, which
is exactly the "maximize requests-in-time" behavior the benchmark expects.
Pinning a knob (e.g. FIXED concurrency) can only constrain this search, so it
cannot do better in the long run -- it can only match or underperform the free
optimizer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..control_mode import Controlled
from .base import Decision, Sample, make_decision


@dataclass
class GoodputController:
    """Hill-climbs concurrency to maximize measured successful goodput."""

    name: str = "goodput"

    step: float = 1.0
    """Additive step used for fine adjustments near the peak."""
    growth: float = 0.5
    """Proportional slow-start growth applied while goodput keeps improving."""
    improve_ratio: float = 0.05
    """Goodput must move more than 5% to count as improved/regressed (noise band)."""
    throttle_threshold: float = 0.02
    """Server-throttle ratio above which we back off multiplicatively."""
    backoff_factor: float = 0.5
    """Multiplier applied to concurrency on a throttle signal."""
    throttle_cooldown: float = 2.0
    """Seconds to hold after a throttle before probing upward again."""
    ceiling_fraction: float = 0.9
    """Climb back only to this fraction of the remembered throttle ceiling."""

    _last_goodput: float = field(default=-1.0, repr=False)
    _direction: int = field(default=1, repr=False)
    _ceiling: float | None = field(default=None, repr=False)
    _cooldown_until: float | None = field(default=None, repr=False)

    def _hold(
        self, knob: Controlled[float], sample: Sample, current: float, reason: str
    ) -> tuple[Controlled[float], Decision]:
        return make_decision(
            knob, sample, current, reason=reason,
            expected_effect="hold concurrency at the sustainable level",
            confidence=0.8,
        )

    def decide(
        self, knob: Controlled[float], sample: Sample
    ) -> tuple[Controlled[float], Decision]:
        current = knob.current() or 1.0
        now = sample.timestamp
        goodput = sample.goodput

        # Genuine overload: the server is throttling us -> back off and remember
        # the concurrency that tripped it (ssthresh-style ceiling).
        if sample.throttle_ratio > self.throttle_threshold:
            self._ceiling = current
            self._cooldown_until = now + self.throttle_cooldown
            self._last_goodput = goodput
            self._direction = 1
            proposed = max(1.0, current * self.backoff_factor)
            return make_decision(
                knob, sample, proposed,
                reason=(
                    f"throttle_ratio {sample.throttle_ratio:.3f} > {self.throttle_threshold}; "
                    f"multiplicative backoff (ceiling={current:.0f})"
                ),
                expected_effect="relieve server throttling to restore sustainable goodput",
                confidence=0.9,
            )

        # Post-throttle cooldown: hold to stabilize before probing again.
        if self._cooldown_until is not None and now < self._cooldown_until:
            self._last_goodput = goodput
            return self._hold(knob, sample, current, "post-throttle cooldown; holding")

        # Ceiling guard: sit just below the level that caused throttling.
        cap = self._ceiling * self.ceiling_fraction if self._ceiling is not None else None
        if cap is not None and current >= cap:
            self._last_goodput = goodput
            return self._hold(
                knob, sample, current,
                f"holding below throttle ceiling (~{self._ceiling:.0f})",
            )

        # Bootstrap: no prior goodput yet -> probe upward.
        if self._last_goodput < 0.0:
            self._last_goodput = goodput
            proposed = current + max(self.step, current * self.growth)
            if cap is not None:
                proposed = min(proposed, cap)
            return make_decision(
                knob, sample, proposed,
                reason="initial probe: raising concurrency to find the goodput peak",
                expected_effect="increase successful goodput",
                confidence=0.6,
            )

        prev = self._last_goodput
        self._last_goodput = goodput
        improved = goodput > prev * (1.0 + self.improve_ratio)
        regressed = goodput < prev * (1.0 - self.improve_ratio)

        if improved:
            # The last move helped: keep going that way, slow-start sized.
            delta = max(self.step, current * self.growth) * self._direction
            proposed = current + delta
            reason = f"goodput rising ({prev:.1f}->{goodput:.1f}/s); continue probing"
            effect = "ride the goodput gradient upward"
        elif regressed:
            # The last move hurt: trim concurrency downward. We always back off
            # (never flip back up on consecutive drops) so we converge to the
            # peak from above instead of oscillating, but the trim is gentle so
            # we never collapse goodput the way a latency controller would.
            self._direction = -1
            trim = max(self.step, current * self.growth * 0.2)
            proposed = current - trim
            reason = f"goodput fell ({prev:.1f}->{goodput:.1f}/s); trim toward the peak"
            effect = "step back toward the goodput-maximizing concurrency"
        else:
            # Plateau: gently probe upward to seek any remaining headroom.
            self._direction = 1
            proposed = current + self.step
            reason = f"goodput stable (~{goodput:.1f}/s); gentle upward probe"
            effect = "test for additional sustainable headroom"

        proposed = max(1.0, proposed)
        if cap is not None:
            proposed = min(proposed, cap)
        return make_decision(
            knob, sample, proposed, reason=reason, expected_effect=effect, confidence=0.7,
        )

