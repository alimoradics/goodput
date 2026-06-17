# Contributing to goodput

Thanks for your interest! This project values correctness, bounded operation,
explainability, and strong typing.

## Development setup

```bash
python -m venv .venv
. .venv/Scripts/activate   # Windows;  source .venv/bin/activate on Unix
pip install -e ".[dev,http2]"
pytest
```

## Standards

- **Python ≥ 3.10**, `src/` layout, full type hints, `py.typed`.
- **Ruff** for lint/format: `ruff check src tests`.
- **mypy --strict** (or strict Pyright) for typing.
- **pytest** + **Hypothesis** for tests; use the deterministic `ManualClock` and
  the `SimTransport` for engine/controller tests — no real network in unit tests.
- Conventional Commits for messages (`feat:`, `fix:`, `docs:`, `test:`, …).

## Invariants we will not regress

These are enforced by tests and must stay true (see brief §36):

- fixed values never change; bounded values never exceed bounds;
- disabled capabilities stay disabled;
- one logical request → one terminal state; attempts counted separately;
- non-idempotent operations are not retried without explicit permission;
- queues stay bounded; no permit leaks; secrets never appear in serialized output.

## Out of scope

We do not accept contributions adding offensive capabilities unrelated to
throughput/throttle validation (see [`SECURITY.md`](SECURITY.md)).

## Pull requests

1. Add/extend tests for your change.
2. Run `ruff check`, `mypy`, and `pytest` locally.
3. Update `CHANGELOG.md` under *Unreleased*.
4. Keep the repository runnable.
