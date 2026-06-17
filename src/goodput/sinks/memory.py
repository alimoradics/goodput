"""Bounded in-memory result sink (brief §28).

Retains at most ``max_results`` terminal results in a ring buffer; older results
are dropped (with a recorded drop count) so memory stays bounded under very large
runs. Useful for tests and small workloads where you want the results back.
"""

from __future__ import annotations

from collections import deque

from ..models import LogicalResult
from .base import SinkFailurePolicy


class MemorySink:
    """Keeps the most recent ``max_results`` results in memory."""

    def __init__(
        self,
        *,
        max_results: int = 100_000,
        failure_policy: SinkFailurePolicy = SinkFailurePolicy.LOG_AND_CONTINUE,
    ) -> None:
        self.failure_policy = failure_policy
        self._results: deque[LogicalResult] = deque(maxlen=max_results)
        self.dropped = 0
        self._max = max_results

    async def open(self) -> None:
        return None

    async def write(self, result: LogicalResult) -> None:
        if len(self._results) == self._max:
            self.dropped += 1
        self._results.append(result)

    async def aclose(self) -> None:
        return None

    @property
    def results(self) -> list[LogicalResult]:
        return list(self._results)

    def __len__(self) -> int:
        return len(self._results)
