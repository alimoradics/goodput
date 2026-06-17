"""Result sink protocol and failure policies (brief §28).

Sinks consume terminal :class:`~goodput.models.LogicalResult` records. They have
an explicit lifecycle (``open``/``write``/``aclose``) and an explicit failure
policy so a misbehaving sink does not silently lose data or crash the run.
"""

from __future__ import annotations

import enum
from typing import Protocol

from ..models import LogicalResult


class SinkFailurePolicy(str, enum.Enum):
    """What to do when a sink write fails (brief §28)."""

    FAIL_RUN = "fail_run"
    RETRY = "retry"
    DISABLE = "disable"
    LOG_AND_CONTINUE = "log_and_continue"


class ResultSink(Protocol):
    """A destination for terminal logical-request results."""

    failure_policy: SinkFailurePolicy

    async def open(self) -> None: ...

    async def write(self, result: LogicalResult) -> None: ...

    async def aclose(self) -> None: ...
