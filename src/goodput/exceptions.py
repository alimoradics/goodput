"""The goodput exception hierarchy (brief §32).

All library-raised errors derive from :class:`GoodputError` so callers can catch
the whole family with one ``except``.
"""

from __future__ import annotations


class GoodputError(Exception):
    """Base class for all goodput errors."""


class ConfigError(GoodputError):
    """Invalid or contradictory configuration detected before/at validation."""


class ConstraintViolation(GoodputError):
    """A hard constraint could not be satisfied (brief §7, §8)."""


class AuthorizationError(GoodputError):
    """A request targeted a host/CIDR outside the configured allowlist (brief §2)."""


class EmergencyStop(GoodputError):
    """Raised to abort a run immediately via the emergency-stop mechanism."""


class SinkError(GoodputError):
    """A result sink failed (handling governed by the sink's failure policy)."""


class PluginError(GoodputError):
    """A plugin failed to load or initialize (failure-isolated)."""
