"""Example: authorized throttle-scope testing with ISOLATED_FOR_TEST.

This configuration keeps independent limiter/circuit state per route + credential
+ source IP, so an *authorized* test can observe whether throttling is shared or
can be bypassed across those dimensions (brief §13).

AUTHORIZED USE ONLY. You must have written permission from the target owner. This
library does not grant permission to test any system. See SECURITY.md / docs/legal.md.
"""

from __future__ import annotations

import goodput as gp
from goodput.engine import Engine
from goodput.routing.route import Route, RouteKind, RoutePool


async def main() -> None:
    pool = RoutePool(
        routes=[
            Route(id="direct", kind=RouteKind.DIRECT, credential_scope="key-A"),
            Route(id="proxy-1", kind=RouteKind.HTTP_PROXY,
                  proxy_url="http://proxy1.internal:8080", credential_scope="key-B"),
        ],
        active_count=gp.fixed(2, name="active_route_count"),
    )

    config = gp.EngineConfig(
        # Each route/credential/IP gets its own limiter + circuit state.
        throttle_scope=gp.ThrottleScopeMode.ISOLATED_FOR_TEST,
        global_concurrency=gp.fixed(20),
        mode=gp.Mode.EXPERIMENTAL,
        # Always set ceilings for production testing (brief §2).
        safety=gp.SafetyCeilings(max_logical_requests=5000, max_runtime_seconds=60),
        authorization=gp.AuthorizationContext(
            authorization_reference="TICKET-1234",
            operator="alice@example.com",
            allowed_hosts=("api.authorized-target.example",),
        ),
    )

    async with Engine(config, routes=pool) as engine:
        run = await engine.run(
            gp.repeat(gp.Request("GET", "https://api.authorized-target.example/v1/items"),
                      times=5000)
        )
    rpt = run.report
    print(rpt.summary())
    print("\nThrottle observations are per-route; compare route_success to see whether")
    print("isolating routes/credentials increased successful goodput.")


if __name__ == "__main__":
    import anyio

    anyio.run(main)
