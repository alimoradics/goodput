"""In-process event bus (brief §23).

The engine emits structured events; subscribers (sinks, the live CLI display,
optional Prometheus/OTel exporters) consume them. Emission is best-effort and
failure-isolated: a misbehaving subscriber can never crash the engine.

No logging is configured at import time (brief §4). Events carry already-redacted
data — redaction happens at the producer, not here.
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class EventType(str, enum.Enum):
    RUN_STARTED = "run_started"
    RUN_STOPPED = "run_stopped"
    REQUEST_ACCEPTED = "request_accepted"
    REQUEST_REJECTED = "request_rejected"
    REQUEST_QUEUED = "request_queued"
    REQUEST_ADMITTED = "request_admitted"
    ROUTE_SELECTED = "route_selected"
    ATTEMPT_STARTED = "attempt_started"
    ATTEMPT_COMPLETED = "attempt_completed"
    RETRY_SCHEDULED = "retry_scheduled"
    LOGICAL_SUCCEEDED = "logical_succeeded"
    LOGICAL_FAILED = "logical_failed"
    THROTTLE_DETECTED = "throttle_detected"
    CIRCUIT_CHANGED = "circuit_changed"
    ROUTE_QUARANTINED = "route_quarantined"
    ROUTE_RECOVERED = "route_recovered"
    ADAPTIVE_DECISION = "adaptive_decision"
    CONSTRAINT_VIOLATION = "constraint_violation"
    CHECKPOINT_SAVED = "checkpoint_saved"
    SINK_FAILURE = "sink_failure"


@dataclass
class Event:
    """A structured engine event. ``data`` must already be redaction-safe."""

    type: EventType
    timestamp: float
    data: dict[str, Any] = field(default_factory=dict)


Subscriber = Callable[[Event], None]


class EventBus:
    """A synchronous, failure-isolated fan-out bus."""

    def __init__(self) -> None:
        self._subscribers: list[Subscriber] = []
        self.emit_errors = 0

    def subscribe(self, subscriber: Subscriber) -> Callable[[], None]:
        """Register a subscriber; returns an unsubscribe callable."""
        self._subscribers.append(subscriber)

        def _unsub() -> None:
            try:
                self._subscribers.remove(subscriber)
            except ValueError:
                pass

        return _unsub

    def emit(self, event: Event) -> None:
        for sub in self._subscribers:
            try:
                sub(event)
            except Exception:
                # A broken subscriber must never break the engine (brief §23).
                self.emit_errors += 1
