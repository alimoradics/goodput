"""High-level convenience API (brief §32).

Small, intuitive entry points that wrap the :class:`~goodput.engine.Engine`:

* :func:`run` — execute an async request source and return a :class:`RunResult`.
* :func:`run_sync` — a synchronous wrapper for scripts/notebooks.

Power users instantiate :class:`~goodput.engine.Engine` directly for full control
over transport, routes, selectors, controllers, and sinks.
"""

from __future__ import annotations

import anyio

from .config import EngineConfig
from .engine import Engine, RunResult
from .sources import RequestSource


async def run(source: RequestSource, *, config: EngineConfig | None = None, **kwargs: object) -> RunResult:
    """Execute ``source`` with a fresh engine and return the run result.

    Extra keyword arguments are forwarded to :class:`~goodput.engine.Engine`
    (e.g. ``routes=``, ``selector=``, ``controller=``, ``sinks=``, ``seed=``).
    """
    async with Engine(config, **kwargs) as engine:  # type: ignore[arg-type]
        return await engine.run(source)


def run_sync(source: RequestSource, *, config: EngineConfig | None = None, **kwargs: object) -> RunResult:
    """Synchronous wrapper around :func:`run` (brief §32 convenience wrapper)."""
    return anyio.run(lambda: run(source, config=config, **kwargs))
