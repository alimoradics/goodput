"""Throttle-scope resolution (brief §13).

The scope resolver maps an (attempt, route) pair to a *scope key*. Limiter and
circuit state are keyed by this string, so the scope mode directly controls
whether throttle/limiter state is **shared** across routes/credentials/etc. or
**isolated** for authorized testing of whether throttling can be bypassed.

The library never merges isolated scopes behind the user's back (brief §13, §44).
"""

from __future__ import annotations

from collections.abc import Callable

from .config import ThrottleScopeMode
from .models import Request
from .routing.route import Route

ScopeResolver = Callable[[Request, Route], str]


def make_scope_resolver(
    mode: ThrottleScopeMode,
    *,
    custom: ScopeResolver | None = None,
) -> ScopeResolver:
    """Build a scope-key resolver for the configured mode."""
    if mode is ThrottleScopeMode.CUSTOM:
        if custom is None:
            raise ValueError("ThrottleScopeMode.CUSTOM requires a custom resolver")
        return custom

    if mode is ThrottleScopeMode.SHARED:
        # One shared limiter/circuit state across everything.
        return lambda req, route: "shared"

    if mode is ThrottleScopeMode.ISOLATED_FOR_TEST:
        # Independent state per route + credential + source IP, so an authorized
        # test can observe whether throttling is bypassable across these axes.
        def _isolated(req: Request, route: Route) -> str:
            cred = req.credential_scope or route.credential_scope or "-"
            ip = route.local_address or "-"
            return f"route={route.id}|cred={cred}|ip={ip}"

        return _isolated

    # DECLARED / INFERRED default: scope per origin (host) — the most common
    # real-world throttle scope. INFERRED additionally drives the inference
    # reporter (see report findings), but the live keying is per-origin.
    def _declared(req: Request, route: Route) -> str:
        host = _host_of(req.url)
        return f"origin={host}"

    return _declared


def _host_of(url: str) -> str:
    if "://" not in url:
        return url
    rest = url.split("://", 1)[1]
    authority = rest.split("/", 1)[0]
    if "@" in authority:
        authority = authority.rpartition("@")[2]
    return authority
