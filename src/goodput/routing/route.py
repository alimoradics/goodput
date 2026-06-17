"""The :class:`Route` abstraction and route pool (brief §11, §12).

A route is a first-class egress path — never just a fallback. Routes carry the
transport configuration (proxy, local source IP, TLS) and per-route control
knobs (concurrency, weight). The engine builds one persistent transport per
route (brief §22: never a client per request) and selects among active routes.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

from ..control_mode import Controlled, ControlMode, disabled


class RouteKind(str, enum.Enum):
    DIRECT = "direct"
    DIRECT_BOUND_IPV4 = "direct_bound_ipv4"
    DIRECT_BOUND_IPV6 = "direct_bound_ipv6"
    HTTP_PROXY = "http_proxy"
    SOCKS_PROXY = "socks_proxy"
    CUSTOM = "custom"


@dataclass
class Route:
    """One egress route. Immutable identity (``id``), mutable runtime weight."""

    id: str
    kind: RouteKind = RouteKind.DIRECT
    proxy_url: str | None = None
    local_address: str | None = None
    """Local source IP to bind (brief §12)."""
    region: str | None = None
    weight: float = 1.0
    """Selection weight; the optimizer may change this if route_weights is ADAPTIVE."""
    concurrency: Controlled[int] = field(
        default_factory=lambda: disabled(name="per_route_concurrency")
    )
    credential_scope: str | None = None
    enabled: bool = True
    meta: dict[str, str] = field(default_factory=dict)

    def describe(self) -> str:
        parts = [self.kind.value]
        if self.proxy_url:
            parts.append(f"proxy={_redact_proxy(self.proxy_url)}")
        if self.local_address:
            parts.append(f"src={self.local_address}")
        if self.region:
            parts.append(f"region={self.region}")
        return f"{self.id}({', '.join(parts)})"


def _redact_proxy(url: str) -> str:
    if "@" in url and "://" in url:
        scheme, rest = url.split("://", 1)
        _creds, _, host = rest.rpartition("@")
        return f"{scheme}://***@{host}"
    return url


@dataclass
class RoutePool:
    """A configured set of routes with active-count authority (brief §11).

    ``active_count`` is a :class:`Controlled` knob: FIXED means "keep exactly N
    active whenever possible"; ADAPTIVE selection lets the optimizer choose
    *which* are active, but a FIXED count must be preserved (brief §6, §11).
    """

    routes: list[Route]
    active_count: Controlled[int]
    weights_mode: ControlMode = ControlMode.FIXED
    replacement_enabled: bool = True
    """If False, a failed route is reported as degraded, not replaced (brief §6)."""

    def __post_init__(self) -> None:
        ids = [r.id for r in self.routes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate route ids in pool")
        if not self.routes:
            raise ValueError("route pool must contain at least one route")

    @classmethod
    def single_direct(cls) -> RoutePool:
        """The default pool: one direct route, fixed active count of 1."""
        from ..control_mode import fixed

        return cls(
            routes=[Route(id="direct")],
            active_count=fixed(1, name="active_route_count"),
        )

    def active(self) -> list[Route]:
        return [r for r in self.routes if r.enabled]

    def by_id(self, route_id: str) -> Route | None:
        for r in self.routes:
            if r.id == route_id:
                return r
        return None

    @property
    def required_active(self) -> int | None:
        """The active route count the engine must maintain, if fixed."""
        if self.active_count.mode is ControlMode.FIXED:
            return self.active_count.value
        return self.active_count.current()
