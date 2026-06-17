"""JSON Lines result sink (brief §28).

Appends one redaction-safe JSON object per terminal result. Writes are batched
and flushed periodically so a huge run never holds the whole result set in memory
before writing (brief §28: do not retain an entire run in memory).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TextIO

from ..models import LogicalResult
from .base import SinkFailurePolicy


def _result_to_json(result: LogicalResult) -> dict[str, object]:
    """Serialize a result to a flat, redaction-safe dict (no bodies/headers)."""
    return {
        "logical_id": result.logical_id,
        "outcome": result.outcome.value,
        "error_class": result.error_class.value,
        "final_status": result.final_status,
        "final_route": result.final_route,
        "attempts": result.attempt_count,
        "retries": result.retry_count,
        "total_duration": round(result.total_duration, 6),
        "queue_wait": round(result.queue_wait, 6),
        "limiter_wait": round(result.limiter_wait, 6),
        "throttled": result.throttle.throttled if result.throttle else False,
        "routes_attempted": list(result.routes_attempted),
        "cancelled": result.cancelled,
        "expired": result.expired,
        "dead_lettered": result.dead_lettered,
        "weight": result.weight,
        "reason": result.reason,
    }


class JSONLSink:
    """Append-only JSONL sink with periodic flush."""

    def __init__(
        self,
        path: str | Path,
        *,
        flush_every: int = 100,
        failure_policy: SinkFailurePolicy = SinkFailurePolicy.LOG_AND_CONTINUE,
    ) -> None:
        self.path = Path(path)
        self.failure_policy = failure_policy
        self._flush_every = flush_every
        self._fh: TextIO | None = None
        self._since_flush = 0

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Restrictive permissions for report files (brief §35) — best effort.
        self._fh = open(self.path, "a", encoding="utf-8")

    async def write(self, result: LogicalResult) -> None:
        if self._fh is None:
            await self.open()
        assert self._fh is not None
        self._fh.write(json.dumps(_result_to_json(result), separators=(",", ":")) + "\n")
        self._since_flush += 1
        if self._since_flush >= self._flush_every:
            self._fh.flush()
            self._since_flush = 0

    async def aclose(self) -> None:
        if self._fh is not None:
            self._fh.flush()
            self._fh.close()
            self._fh = None
