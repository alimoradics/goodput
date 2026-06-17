"""Example: fixed source IPs with fixed concurrency per IP, adaptive global rate.

Mirrors brief §12: exactly N source IPs, exactly K concurrent calls per IP, and
the optimizer is allowed to adjust only the global request rate around those
fixed invariants.

NOTE: binding to source IPs requires those addresses to actually exist on a local
interface. Replace the placeholders with real local addresses before running.
"""

from __future__ import annotations

import goodput as gp
from goodput.engine import Engine
from goodput.routing.route import Route, RouteKind, RoutePool


def build_pool(source_ips: list[str], per_ip_concurrency: int) -> RoutePool:
    routes = [
        Route(
            id=f"ip-{i}",
            kind=RouteKind.DIRECT_BOUND_IPV4,
            local_address=ip,
            # Per-route (per-IP) concurrency is FIXED — an invariant.
            concurrency=gp.fixed(per_ip_concurrency, name="per_route_concurrency"),
        )
        for i, ip in enumerate(source_ips)
    ]
    return RoutePool(
        routes=routes,
        # Exactly len(source_ips) active routes — the optimizer cannot change this.
        active_count=gp.fixed(len(source_ips), name="active_route_count"),
    )


async def main() -> None:
    source_ips = ["10.0.0.10", "10.0.0.11"]  # <-- real local addresses
    pool = build_pool(source_ips, per_ip_concurrency=15)

    config = gp.EngineConfig(
        # Global pacing is the only thing the optimizer may move here.
        request_rate=gp.bounded_adaptive(minimum=10.0, maximum=5000.0, initial=100.0),
        global_concurrency=gp.fixed(len(source_ips) * 15),
    )
    async with Engine(config, routes=pool) as engine:
        run = await engine.run(
            gp.repeat(gp.Request("GET", "https://example.internal/health"), times=1000)
        )
    print(run.report.summary())


if __name__ == "__main__":
    import anyio

    anyio.run(main)
