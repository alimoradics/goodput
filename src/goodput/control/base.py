"""Controller protocol, observation samples, and decision records (brief §10).

A controller observes a :class:`Sample` (the closed-loop feedback) and proposes a
new value for a single :class:`~goodput.control_mode.Controlled` knob via
:meth:`Controller.decide`, returning a :class:`Decision`. The decision is fully
auditable (brief §10, §23): it records the previous and new values, the control
mode and bounds in force, the observations and confidence, the reason, and the
expected effect — and later the *observed* effect once measured.

Controllers never see FIXED knobs (the engine filters them out), so a controller
*cannot* violate authority. The knob's own :meth:`propose` additionally clamps to
bounds, so even a buggy controller cannot exceed BOUNDED_ADAPTIVE limits.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..control_mode import Controlled


@dataclass
class Sample:
    """A window of measured signals fed to controllers (brief §10)."""

    timestamp: float
    goodput: float
    """Successful logical requests per second over the window."""
    attempt_rate: float = 0.0
    error_ratio: float = 0.0
    throttle_ratio: float = 0.0
    in_flight: int = 0
    p50_latency: float = 0.0
    p95_latency: float = 0.0
    p99_latency: float = 0.0
    min_latency: float = 0.0
    queue_wait: float = 0.0
    limiter_wait: float = 0.0
    retry_amplification: float = 0.0
    event_loop_delay: float = 0.0


@dataclass
class Decision:
    """An auditable record of one adaptive decision (brief §10, §23)."""

    variable: str
    previous: object
    new: object
    accepted: bool
    mode: str
    reason: str
    confidence: float = 1.0
    bounds: tuple[object, object] = (None, None)
    expected_effect: str = ""
    observed_effect: str | None = None
    sample: Sample | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "variable": self.variable,
            "previous": self.previous,
            "new": self.new,
            "accepted": self.accepted,
            "mode": self.mode,
            "reason": self.reason,
            "confidence": self.confidence,
            "bounds": list(self.bounds),
            "expected_effect": self.expected_effect,
            "observed_effect": self.observed_effect,
        }


class Controller(Protocol):
    """Adapts a single knob based on samples."""

    name: str

    def decide(self, knob: Controlled[float], sample: Sample) -> tuple[Controlled[float], Decision]:
        """Return the (possibly updated) knob and a decision record."""
        ...


def make_decision(
    knob: Controlled[float],
    sample: Sample,
    proposed: float,
    *,
    reason: str,
    expected_effect: str,
    confidence: float = 1.0,
) -> tuple[Controlled[float], Decision]:
    """Helper: apply a proposal through the knob's authority and build a Decision."""
    previous = knob.current()
    new_knob, accepted, propose_reason = knob.propose(proposed)
    decision = Decision(
        variable=knob.name,
        previous=previous,
        new=new_knob.current(),
        accepted=accepted,
        mode=knob.mode.value,
        reason=f"{reason}; {propose_reason}",
        confidence=confidence,
        bounds=(knob.minimum, knob.maximum),
        expected_effect=expected_effect,
        sample=sample,
    )
    return new_knob, decision
