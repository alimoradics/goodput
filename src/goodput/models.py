"""Core domain models: requests, attempts, results, and classifications.

The central invariant of the whole library (brief §1, §18, §43) lives here:
**a logical request is distinct from its attempts.** One logical request has
exactly one terminal :class:`Outcome`; it may comprise several
:class:`AttemptRecord`s. If a logical request succeeds after four failed
attempts, accounting reports *one* success and *five* attempts (four retries).
"""

from __future__ import annotations

import enum
import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

# A monotonically increasing counter for default logical-request IDs. Process
# local and cheap; never used as a high-cardinality metric label (brief §23).
_id_counter = itertools.count(1)


def _next_id() -> str:
    return f"lr-{next(_id_counter)}"


class Outcome(str, enum.Enum):
    """Terminal classification of a *logical* request."""

    SUCCESS = "success"
    FAILURE = "failure"
    THROTTLED = "throttled"
    """Failed terminally because of throttling (kept distinct for reporting)."""
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    """Exceeded its deadline before completing."""
    SKIPPED = "skipped"
    DEAD_LETTERED = "dead_lettered"


class ErrorClass(str, enum.Enum):
    """Coarse failure taxonomy used for attribution (brief §20)."""

    NONE = "none"
    DNS = "dns"
    CONNECT = "connect"
    TLS = "tls"
    PROXY = "proxy"
    TIMEOUT = "timeout"
    READ = "read"
    WRITE = "write"
    HTTP_STATUS = "http_status"
    THROTTLE = "throttle"
    AUTH = "auth"
    APPLICATION = "application"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Request:
    """An immutable HTTP request template (brief §15).

    Bodies must be replayable for safe retries; streaming/non-replayable bodies
    should be marked via ``idempotent=False`` (see :mod:`goodput.retry`).
    """

    method: str
    url: str
    params: Sequence[tuple[str, str]] = ()
    headers: Mapping[str, str] = field(default_factory=dict)
    json: Any = None
    content: bytes | None = None
    data: Mapping[str, str] | None = None
    timeout: float | None = None
    deadline: float | None = None
    """Absolute monotonic deadline; the request must not *start* after this."""
    idempotent: bool | None = None
    """``None`` → infer from method; ``True``/``False`` → explicit override."""
    priority: int = 0
    workload_class: str = "default"
    tags: tuple[str, ...] = ()
    weight: float = 1.0
    """Logical cost/weight for weighted rate limiting and goodput accounting."""
    route_restrictions: tuple[str, ...] = ()
    affinity_key: str | None = None
    credential_scope: str | None = None
    session_scope: str | None = None
    meta: Mapping[str, Any] = field(default_factory=dict)

    def is_idempotent(self) -> bool:
        """Resolve idempotency: explicit override wins, else method semantics."""
        if self.idempotent is not None:
            return self.idempotent
        return self.method.upper() in {"GET", "HEAD", "OPTIONS", "PUT", "DELETE", "TRACE"}


@dataclass
class LogicalRequest:
    """A unit of work that must terminate in exactly one :class:`Outcome`."""

    request: Request
    id: str = field(default_factory=_next_id)
    enqueued_at: float | None = None
    admitted_at: float | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class AttemptRecord:
    """One physical attempt of a logical request."""

    attempt_number: int
    route_id: str | None = None
    source_ip: str | None = None
    started_at: float = 0.0
    finished_at: float | None = None
    status_code: int | None = None
    error_class: ErrorClass = ErrorClass.NONE
    error_message: str | None = None
    bytes_received: int = 0
    throttle: ThrottleSignal | None = None
    # Phase timings where measurable (seconds).
    queue_wait: float = 0.0
    limiter_wait: float = 0.0
    pool_wait: float = 0.0

    @property
    def duration(self) -> float | None:
        if self.finished_at is None:
            return None
        return self.finished_at - self.started_at


@dataclass
class ThrottleSignal:
    """Evidence and interpretation of a throttling event (brief §14)."""

    throttled: bool
    confidence: float = 1.0
    severity: float = 1.0
    likely_scope: str | None = None
    retry_after: float | None = None
    """Server-directed delay in seconds, if any."""
    reset_at: float | None = None
    evidence: tuple[str, ...] = ()
    should_reduce_concurrency: bool = True
    should_reduce_rate: bool = True
    should_reallocate_route: bool = False
    should_open_circuit: bool = False
    is_security_finding: bool = False


@dataclass
class Classification:
    """Result of running classifiers over a response/attempt."""

    outcome: Outcome
    error_class: ErrorClass = ErrorClass.NONE
    retryable: bool = False
    throttle: ThrottleSignal | None = None
    reason: str = ""


@dataclass
class LogicalResult:
    """The terminal record for one logical request (brief §25)."""

    logical_id: str
    outcome: Outcome
    error_class: ErrorClass = ErrorClass.NONE
    attempts: list[AttemptRecord] = field(default_factory=list)
    final_status: int | None = None
    final_route: str | None = None
    total_duration: float = 0.0
    queue_wait: float = 0.0
    limiter_wait: float = 0.0
    pool_wait: float = 0.0
    throttle: ThrottleSignal | None = None
    body_preview: bytes | None = None
    body_truncated: bool = False
    weight: float = 1.0
    cancelled: bool = False
    expired: bool = False
    deduplicated: bool = False
    dead_lettered: bool = False
    reason: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def retry_count(self) -> int:
        """Retries = attempts minus the first try (never negative)."""
        return max(0, len(self.attempts) - 1)

    @property
    def attempt_count(self) -> int:
        return len(self.attempts)

    @property
    def succeeded(self) -> bool:
        return self.outcome is Outcome.SUCCESS

    @property
    def routes_attempted(self) -> tuple[str, ...]:
        seen: list[str] = []
        for a in self.attempts:
            if a.route_id and a.route_id not in seen:
                seen.append(a.route_id)
        return tuple(seen)

    @property
    def source_ips_attempted(self) -> tuple[str, ...]:
        seen: list[str] = []
        for a in self.attempts:
            if a.source_ip and a.source_ip not in seen:
                seen.append(a.source_ip)
        return tuple(seen)
