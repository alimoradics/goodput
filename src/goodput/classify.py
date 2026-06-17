"""Classification of attempts into success / throttle / error (brief §14).

Classification is fully pluggable. The engine runs, in order:

1. a :class:`ThrottleClassifier` (does this attempt evidence throttling?),
2. a :class:`SuccessClassifier` (is this a logical success?),
3. an :class:`ErrorClassifier` (if not success, what kind of error, retryable?).

Default implementations cover the common cases (2xx success, 429/Retry-After
throttle, 5xx retryable). Users supply their own by implementing the protocols
or passing predicate callbacks to :class:`Classifiers.build`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from .models import Classification, ErrorClass, Outcome, ThrottleSignal
from .retry_after import parse_rate_limit_headers, parse_retry_after


@dataclass
class ResponseView:
    """The minimal, transport-agnostic view classifiers operate on.

    Keeping this separate from httpx's ``Response`` lets simulations and tests
    classify without a real HTTP layer, and keeps body access bounded.
    """

    status_code: int | None
    headers: Mapping[str, str]
    elapsed: float
    body_preview: bytes = b""
    error_class: ErrorClass = ErrorClass.NONE
    error_message: str | None = None
    now_epoch: float | None = None


# A user predicate may be sync or async and returns a bool or a Classification.
SyncPredicate = Callable[[ResponseView], bool]
ThrottlePredicate = Callable[[ResponseView], ThrottleSignal | None]


class SuccessClassifier(Protocol):
    def __call__(self, view: ResponseView) -> bool: ...


class ThrottleClassifier(Protocol):
    def __call__(self, view: ResponseView) -> ThrottleSignal | None: ...


class ErrorClassifier(Protocol):
    def __call__(self, view: ResponseView) -> tuple[ErrorClass, bool]:
        """Return ``(error_class, retryable)``."""
        ...


# -- defaults ------------------------------------------------------------------


def default_success(view: ResponseView, *, ok_statuses: range = range(200, 300)) -> bool:
    return view.status_code is not None and view.status_code in ok_statuses


def default_throttle(
    view: ResponseView,
    *,
    throttle_statuses: frozenset[int] = frozenset({429}),
) -> ThrottleSignal | None:
    """Detect throttling from status + Retry-After + rate-limit headers."""
    evidence: list[str] = []
    throttled = False
    retry_after: float | None = None
    reset_at: float | None = None

    if view.status_code in throttle_statuses:
        throttled = True
        evidence.append(f"status={view.status_code}")

    ra = parse_retry_after(_get(view.headers, "retry-after"), now_epoch=view.now_epoch)
    if ra is not None:
        retry_after = ra
        evidence.append(f"retry-after={ra:g}s")
        # Retry-After on a 503 is a strong throttle/overload signal too.
        if view.status_code == 503:
            throttled = True

    rl = parse_rate_limit_headers(view.headers, now_epoch=view.now_epoch)
    if rl is not None and rl.exhausted:
        throttled = True
        reset_at = rl.reset_seconds
        evidence.append(f"ratelimit-remaining=0 ({rl.source})")

    if not throttled:
        return None
    return ThrottleSignal(
        throttled=True,
        confidence=1.0 if view.status_code in throttle_statuses else 0.7,
        retry_after=retry_after,
        reset_at=reset_at,
        evidence=tuple(evidence),
    )


def default_error(view: ResponseView) -> tuple[ErrorClass, bool]:
    """Classify a non-success, non-throttle attempt and whether it is retryable."""
    if view.error_class is not ErrorClass.NONE:
        # Transport-level error already classified upstream.
        retryable = view.error_class in {
            ErrorClass.DNS,
            ErrorClass.CONNECT,
            ErrorClass.TLS,
            ErrorClass.PROXY,
            ErrorClass.TIMEOUT,
            ErrorClass.READ,
        }
        return view.error_class, retryable
    sc = view.status_code
    if sc is None:
        return ErrorClass.UNKNOWN, True
    if sc in (401, 403):
        return ErrorClass.AUTH, False
    if 500 <= sc < 600:
        return ErrorClass.HTTP_STATUS, True  # transient server error → retryable
    if 400 <= sc < 500:
        return ErrorClass.HTTP_STATUS, False  # client error → not retryable
    return ErrorClass.HTTP_STATUS, False


def _get(headers: Mapping[str, str], key: str) -> str | None:
    key = key.lower()
    for k, v in headers.items():
        if k.lower() == key:
            return v
    return None


@dataclass
class Classifiers:
    """Bundle of the three classifier stages used by the engine."""

    success: SuccessClassifier
    throttle: ThrottleClassifier
    error: ErrorClassifier

    @classmethod
    def default(cls) -> Classifiers:
        return cls(success=default_success, throttle=default_throttle, error=default_error)

    @classmethod
    def build(
        cls,
        *,
        ok_statuses: Sequence[int] | None = None,
        success: SuccessClassifier | None = None,
        throttle: ThrottleClassifier | None = None,
        error: ErrorClassifier | None = None,
    ) -> Classifiers:
        """Build classifiers from common overrides without writing classes."""
        succ = success
        if succ is None and ok_statuses is not None:
            ok = frozenset(ok_statuses)
            succ = lambda v: v.status_code is not None and v.status_code in ok  # noqa: E731
        return cls(
            success=succ or default_success,
            throttle=throttle or default_throttle,
            error=error or default_error,
        )

    def classify(self, view: ResponseView) -> Classification:
        """Run all stages and produce a single :class:`Classification`."""
        throttle = self.throttle(view)
        if throttle is not None and throttle.throttled:
            return Classification(
                outcome=Outcome.THROTTLED,
                error_class=ErrorClass.THROTTLE,
                retryable=True,
                throttle=throttle,
                reason="throttle classifier matched",
            )
        if self.success(view):
            return Classification(outcome=Outcome.SUCCESS, reason="success classifier matched")
        error_class, retryable = self.error(view)
        return Classification(
            outcome=Outcome.FAILURE,
            error_class=error_class,
            retryable=retryable,
            reason=f"error classifier: {error_class.value} (retryable={retryable})",
        )
