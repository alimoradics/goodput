"""Entry-point plugin registry (brief §31).

Plugins are discovered via standard Python entry points in groups like
``goodput.controllers`` and ``goodput.sinks``. Loading is lazy, version-aware,
failure-isolated (a broken plugin raises :class:`PluginError` only when you try
to load *it*, not at import), and can be disabled entirely for hardened
environments.
"""

from __future__ import annotations

from importlib import metadata
from typing import Any

from .exceptions import PluginError

# Recognized entry-point groups (brief §31).
GROUPS = (
    "goodput.transports",
    "goodput.sources",
    "goodput.controllers",
    "goodput.objectives",
    "goodput.success_classifiers",
    "goodput.throttle_classifiers",
    "goodput.error_classifiers",
    "goodput.route_selectors",
    "goodput.sinks",
    "goodput.metrics_exporters",
    "goodput.report_generators",
    "goodput.checkpoint_stores",
)


class PluginRegistry:
    """Discovers and lazily loads goodput plugins from entry points."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    def discover(self, group: str) -> dict[str, metadata.EntryPoint]:
        """List available plugins in ``group`` without loading them."""
        if not self.enabled:
            return {}
        # Python 3.10+ supports the selectable ``group=`` keyword.
        eps = metadata.entry_points(group=group)
        return {ep.name: ep for ep in eps}

    def load(self, group: str, name: str) -> Any:
        """Load and return the plugin object, isolating load failures."""
        if not self.enabled:
            raise PluginError("plugin system is disabled")
        eps = self.discover(group)
        ep = eps.get(name)
        if ep is None:
            raise PluginError(f"no plugin {name!r} in group {group!r}")
        try:
            return ep.load()
        except Exception as exc:
            raise PluginError(f"failed to load plugin {name!r} from {group!r}: {exc}") from exc

    def discover_all(self) -> dict[str, list[str]]:
        """Map every known group to its available plugin names."""
        return {g: sorted(self.discover(g)) for g in GROUPS}
