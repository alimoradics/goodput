"""Example: call one endpoint many times with adaptive concurrency.

Run:  python examples/01_repeat_endpoint.py
"""

from __future__ import annotations

import goodput as gp


def main() -> None:
    result = gp.run_sync(
        gp.repeat(gp.Request("GET", "https://httpbin.org/get"), times=200),
        config=gp.EngineConfig(
            # The optimizer may tune concurrency within these bounds, nowhere else.
            global_concurrency=gp.bounded_adaptive(minimum=1, maximum=100, initial=10),
        ),
    )
    print(result.report.summary())


if __name__ == "__main__":
    main()
