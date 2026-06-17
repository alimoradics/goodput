"""Retry policy with idempotency safety and budgets (brief §18).

Key rules enforced here:

* **Logical vs. attempt** accounting is preserved: this module decides *whether*
  and *when* to retry; the engine owns attempt records.
* **Non-idempotent operations are not retried** unless the request explicitly
  permits it (``Request.idempotent=True`` or an explicit idempotency key). This
  is a safety default (brief §18, §43).
* **Retry budgets** cap the global retry amplification so a failing target
  cannot trigger a retry storm (brief §10, §36).
* Backoff is exponential with full jitter, and **server-directed delays
  (Retry-After) take precedence** when present.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Classification, Request


@dataclass
class RetryPolicy:
    """Configuration for retry behavior."""

    max_attempts: int = 3
    """Total attempts including the first (so 3 → up to 2 retries)."""
    base_backoff: float = 0.1
    max_backoff: float = 30.0
    multiplier: float = 2.0
    jitter: bool = True
    retry_on_throttle: bool = True
    respect_retry_after: bool = True
    retry_non_idempotent: bool = False
    """If False (default), never retry non-idempotent requests."""

    def backoff_for(self, attempt_number: int, *, rng: float) -> float:
        """Exponential backoff with full jitter. ``rng`` is a 0..1 random draw.

        ``rng`` is injected (not drawn internally) so tests are deterministic and
        so the engine controls the randomness source (brief §36).
        """
        raw = self.base_backoff * (self.multiplier ** max(0, attempt_number - 1))
        capped = min(self.max_backoff, raw)
        if self.jitter:
            return capped * rng
        return capped


@dataclass
class RetryBudget:
    """A token-bucket-style budget bounding global retry amplification.

    Every successful logical request adds ``ratio`` tokens; every retry costs one
    token. When tokens run out, retries are denied even if the policy would
    otherwise allow them — preventing retry storms during widespread failure.
    """

    ratio: float = 0.2
    """Retries permitted per success (e.g. 0.2 → at most ~20% retry overhead)."""
    min_per_second: float = 1.0
    _tokens: float = field(default=10.0)
    _max_tokens: float = field(default=100.0)

    def on_success(self) -> None:
        self._tokens = min(self._max_tokens, self._tokens + self.ratio)

    def on_request(self) -> None:
        # Each logical request grants a tiny baseline so a fully-failing run can
        # still make minimal forward progress (avoids total retry starvation).
        self._tokens = min(self._max_tokens, self._tokens + self.ratio)

    def try_consume(self) -> bool:
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False

    @property
    def tokens(self) -> float:
        return self._tokens


@dataclass
class RetryDecision:
    should_retry: bool
    delay: float = 0.0
    reason: str = ""
    use_alternate_route: bool = False


def decide_retry(
    *,
    request: Request,
    classification: Classification,
    attempt_number: int,
    policy: RetryPolicy,
    budget: RetryBudget | None,
    rng: float,
    now_remaining_deadline: float | None = None,
) -> RetryDecision:
    """Decide whether to retry, honoring idempotency, budget, and deadline."""
    if classification.outcome.value == "success":
        return RetryDecision(False, reason="success")

    if attempt_number >= policy.max_attempts:
        return RetryDecision(False, reason="max_attempts reached")

    if not classification.retryable:
        return RetryDecision(False, reason="classified non-retryable")

    is_throttle = classification.throttle is not None and classification.throttle.throttled
    if is_throttle and not policy.retry_on_throttle:
        return RetryDecision(False, reason="retry_on_throttle disabled")

    # Idempotency safety gate (brief §18).
    if not request.is_idempotent() and not policy.retry_non_idempotent:
        return RetryDecision(
            False,
            reason="non-idempotent request; retry_non_idempotent disabled",
        )

    # Retry budget gate (prevents retry storms).
    if budget is not None and not budget.try_consume():
        return RetryDecision(False, reason="retry budget exhausted")

    # Compute delay: server-directed Retry-After wins when present.
    delay = policy.backoff_for(attempt_number, rng=rng)
    if (
        policy.respect_retry_after
        and classification.throttle is not None
        and classification.throttle.retry_after is not None
    ):
        delay = max(delay, classification.throttle.retry_after)

    # Respect the logical-request deadline: do not schedule a retry we cannot run.
    if now_remaining_deadline is not None and delay >= now_remaining_deadline:
        return RetryDecision(False, reason="retry would exceed deadline")

    return RetryDecision(
        True,
        delay=delay,
        reason=f"retry attempt {attempt_number + 1} in {delay:.3f}s",
        use_alternate_route=is_throttle,
    )
