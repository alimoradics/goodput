"""Parsing of server-directed pacing headers (brief §19).

Handles ``Retry-After`` (delta-seconds or HTTP-date), the IETF ``RateLimit``
draft headers, and legacy ``X-RateLimit-*`` headers. All parsers are total: they
never raise on malformed input, returning ``None`` instead, and they guard
against negative/absurd values and clock skew.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from email.utils import parsedate_to_datetime


def parse_retry_after(value: str | None, *, now_epoch: float | None = None) -> float | None:
    """Parse a ``Retry-After`` header into a delay in seconds.

    Accepts either an integer delta-seconds or an HTTP-date. ``now_epoch`` (Unix
    time) is used to convert a date into a delay; if omitted and the value is a
    date, the absolute epoch-delta cannot be computed and ``None`` is returned.
    Negative or malformed values yield ``None``.
    """
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    # Delta-seconds form.
    if value.isdigit():
        secs = float(value)
        return secs if secs >= 0 else None
    # HTTP-date form.
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    target = dt.timestamp()
    if now_epoch is None:
        return None
    delay = target - now_epoch
    return max(0.0, delay)


@dataclass
class RateLimitInfo:
    """Normalized rate-limit state extracted from response headers."""

    limit: float | None = None
    remaining: float | None = None
    reset_seconds: float | None = None
    """Seconds until the window resets, if derivable."""
    source: str = ""

    @property
    def exhausted(self) -> bool:
        return self.remaining is not None and self.remaining <= 0


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.strip())
    except (ValueError, AttributeError):
        return None


def parse_rate_limit_headers(
    headers: Mapping[str, str], *, now_epoch: float | None = None
) -> RateLimitInfo | None:
    """Extract rate-limit info from IETF or legacy headers (best effort).

    Recognizes (case-insensitively):

    * IETF draft: ``RateLimit-Limit``, ``RateLimit-Remaining``, ``RateLimit-Reset``
      (reset is delta-seconds in the draft).
    * Legacy: ``X-RateLimit-Limit``, ``X-RateLimit-Remaining``,
      ``X-RateLimit-Reset`` (reset may be delta-seconds or an epoch timestamp).
    """
    lower = {k.lower(): v for k, v in headers.items()}

    if "ratelimit-limit" in lower or "ratelimit-remaining" in lower:
        return RateLimitInfo(
            limit=_to_float(lower.get("ratelimit-limit")),
            remaining=_to_float(lower.get("ratelimit-remaining")),
            reset_seconds=_to_float(lower.get("ratelimit-reset")),
            source="ietf",
        )

    if any(k.startswith("x-ratelimit") for k in lower):
        reset_raw = _to_float(lower.get("x-ratelimit-reset"))
        reset_seconds = reset_raw
        # Heuristic: a large value is probably an absolute epoch timestamp.
        if reset_raw is not None and reset_raw > 1_000_000_000 and now_epoch is not None:
            reset_seconds = max(0.0, reset_raw - now_epoch)
        return RateLimitInfo(
            limit=_to_float(lower.get("x-ratelimit-limit")),
            remaining=_to_float(lower.get("x-ratelimit-remaining")),
            reset_seconds=reset_seconds,
            source="legacy",
        )
    return None
