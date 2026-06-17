"""Clock abstraction (brief §4: monotonic clocks; §36: deterministic fake clocks).

Durations are always measured with a *monotonic* clock. Tests and controller
simulations inject a :class:`ManualClock` for determinism — no test ever sleeps
in wall-clock time.
"""

from __future__ import annotations

import time
from typing import Protocol

import anyio


class Clock(Protocol):
    """A source of monotonic time and async sleeping."""

    def now(self) -> float:
        """Monotonic seconds. Only differences are meaningful."""
        ...

    async def sleep(self, seconds: float) -> None:
        """Sleep for ``seconds`` (cancellation-safe)."""
        ...


class MonotonicClock:
    """The production clock: :func:`time.monotonic` + :func:`anyio.sleep`."""

    def now(self) -> float:
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        if seconds > 0:
            await anyio.sleep(seconds)


class ManualClock:
    """A deterministic clock for tests and simulations.

    Time advances only when :meth:`advance` is called. ``sleep`` does not block
    on wall time; it registers a wakeup and yields control so other tasks run.
    For most unit tests, advancing time explicitly between assertions is enough.
    """

    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("cannot move ManualClock backwards")
        self._t += seconds

    async def sleep(self, seconds: float) -> None:
        # Advance virtual time and yield so cooperating tasks make progress.
        self.advance(max(0.0, seconds))
        await anyio.lowlevel.checkpoint()
