"""Command-line interface (brief §33).

Implemented with the standard library ``argparse`` so the CLI works without any
optional dependency. Commands:

* ``validate`` — validate a config file / inline options and print the dry-run plan.
* ``run`` — execute a repeated-endpoint or JSONL workload.
* ``plugins`` — list discovered plugins.
* ``version`` — print the version.

Secrets are never echoed; the CLI discourages putting secrets on the command
line (brief §33) and supports machine-readable JSON output and no-color mode.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .api import run as _run
from .config import EngineConfig, Mode, load_config
from .control_mode import bounded_adaptive, fixed
from .models import Request
from .plugins import PluginRegistry
from .sources import from_jsonl, repeat


def _build_config(args: argparse.Namespace) -> EngineConfig:
    overrides: dict[str, object] = {}
    if args.mode:
        overrides["mode"] = Mode(args.mode)
    if args.timeout:
        overrides["default_timeout"] = args.timeout
    cfg = (
        load_config(Path(args.config), overrides=overrides)
        if args.config
        else EngineConfig(**overrides)
    )
    # Concurrency from CLI (explicit override beats file/defaults — brief §34).
    if args.concurrency is not None:
        if args.adaptive:
            cfg.global_concurrency = bounded_adaptive(
                minimum=1, maximum=args.max_concurrency or args.concurrency * 10,
                initial=args.concurrency, name="global_concurrency",
            )
        else:
            cfg.global_concurrency = fixed(args.concurrency, name="global_concurrency")
    if args.rate is not None:
        cfg.request_rate = fixed(float(args.rate), name="request_rate")
    return cfg


def _cmd_validate(args: argparse.Namespace) -> int:
    cfg = _build_config(args)
    plan = cfg.validate_constraints()
    if args.json:
        print(json.dumps({
            "ok": plan.ok,
            "conflicts": plan.conflicts,
            "warnings": plan.warnings,
        }, indent=2))
    else:
        print(plan.render())
    return 0 if plan.ok else 1


def _cmd_run(args: argparse.Namespace) -> int:
    import anyio

    cfg = _build_config(args)
    plan = cfg.validate_constraints()
    if not plan.ok:
        print("configuration is invalid:", file=sys.stderr)
        print(plan.render(), file=sys.stderr)
        return 1

    if args.jsonl:
        source = from_jsonl(args.jsonl)
    elif args.url:
        source = repeat(Request(args.method, args.url), times=args.count)
    else:
        print("error: provide --url or --jsonl", file=sys.stderr)
        return 2

    sinks = None
    if args.output:
        from .sinks.jsonl import JSONLSink

        sinks = [JSONLSink(args.output)]

    async def _go():  # type: ignore[no-untyped-def]
        return await _run(source, config=cfg, sinks=sinks)

    result = anyio.run(_go)
    if args.json:
        print(json.dumps(result.report.to_dict(), indent=2))
    else:
        print(result.report.summary())
    return 0


def _cmd_plugins(args: argparse.Namespace) -> int:
    registry = PluginRegistry()
    found = registry.discover_all()
    if args.json:
        print(json.dumps(found, indent=2))
    else:
        for group, names in found.items():
            print(f"{group}:")
            for name in names:
                print(f"  - {name}")
            if not names:
                print("  (none)")
    return 0


def _cmd_version(args: argparse.Namespace) -> int:
    print(f"goodput {__version__}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="goodput",
        description="Adaptive HTTP execution engine that maximizes successful goodput.",
    )
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--config", help="path to a TOML/JSON config file")
        p.add_argument("--concurrency", type=int, help="global concurrency")
        p.add_argument("--max-concurrency", type=int, help="upper bound for adaptive concurrency")
        p.add_argument("--adaptive", action="store_true", help="make concurrency bounded-adaptive")
        p.add_argument("--rate", type=float, help="fixed request-start rate (req/s)")
        p.add_argument("--mode", choices=[m.value for m in Mode], help="operating mode")
        p.add_argument("--timeout", type=float, help="default per-request timeout (s)")
        p.add_argument("--json", action="store_true", help="machine-readable JSON output")

    p_val = sub.add_parser("validate", help="validate config and print the plan")
    add_common(p_val)
    p_val.set_defaults(func=_cmd_validate)

    p_run = sub.add_parser("run", help="execute a workload")
    add_common(p_run)
    p_run.add_argument("--url", help="endpoint to call repeatedly")
    p_run.add_argument("--method", default="GET", help="HTTP method for --url")
    p_run.add_argument("--count", type=int, default=100, help="number of requests for --url")
    p_run.add_argument("--jsonl", help="JSONL workload file")
    p_run.add_argument("--output", help="write per-result JSONL to this path")
    p_run.set_defaults(func=_cmd_run)

    p_plug = sub.add_parser("plugins", help="list discovered plugins")
    p_plug.add_argument("--json", action="store_true")
    p_plug.set_defaults(func=_cmd_plugins)

    p_ver = sub.add_parser("version", help="print version")
    p_ver.set_defaults(func=_cmd_version)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:  # graceful Ctrl+C (brief §33)
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
