# CLAUDE.md — goodput

Guidance for Claude Code (and humans) working in this repository. Read this
first. Subdirectory `CLAUDE.md` files add detail for `src/goodput/` and `tests/`.

## What this project is

`goodput` is a production-grade, async-first Python library that executes very
high volumes of HTTP requests while **automatically maximizing sustainable
successful logical-request goodput** — terminally-successful logical requests per
unit time, *not* attempt volume. It is a library first, with an optional CLI,
pluggable policies, route/egress optimization, an adaptive control system, and
support for **authorized** throttling-validation testing.

The full design rationale is in `ARCHITECTURE.md`; conceptual docs in `docs/`.
This file is operational guidance, not a duplicate of those.

## The one-paragraph mental model

A lazy `RequestSource` feeds a **bounded** pipeline: ingress queue → bounded
worker pool (concurrency capped by an `anyio.CapacityLimiter`) → transport →
classifier → result accounting → sinks. A periodic **controller loop** samples
metrics and adjusts *only* the knobs the user marked adaptive. Every tunable is a
`Controlled[T]` that declares whether the optimizer may touch it; FIXED values
are structurally immutable. A logical request may make several attempts but
terminates in exactly one outcome.

## Environment & toolchain

- **Python target is `>=3.10`** (not 3.11). The dev machine only has 3.10, so the
  code is written and tested against 3.10 and is forward-compatible with
  3.11/3.12. `tomllib` is imported with a `tomli` fallback for 3.10. Do not use
  3.11+-only syntax/stdlib without a fallback.
- A virtualenv lives at `.venv/`. Always use it:
  - Tests: `.venv/Scripts/python.exe -m pytest tests/`
  - Lint: `.venv/Scripts/python.exe -m ruff check src tests`
  - Types: `.venv/Scripts/python.exe -m mypy src`
  - Build: `.venv/Scripts/python.exe -m build`
- Shell is PowerShell (or the Bash tool). On Windows the venv binaries are under
  `.venv/Scripts/` (`python.exe`, `goodput.exe`, `ruff`, `mypy`).

## Definition of "done" for any change

A change is not complete until **all three** pass:

```
.venv/Scripts/python.exe -m pytest tests/      # 123 tests, must stay green
.venv/Scripts/python.exe -m ruff check src tests
.venv/Scripts/python.exe -m mypy src           # strict; must report no issues
```

`mypy` runs in **strict** mode and `src` must stay clean. Keep the repo runnable
after every change.

## Invariants that must never regress

These are enforced by tests (`tests/test_control_mode.py`, `test_engine.py`,
`test_retry.py`, `test_routing.py`, …) and encode the project's reason for
existing (brief §36/§43). Do not weaken them:

1. **FIXED values never change.** The optimizer cannot mutate a FIXED knob.
2. **BOUNDED_ADAPTIVE values never exceed their `[minimum, maximum]`.**
3. **DISABLED capabilities stay off.**
4. **One logical request → exactly one terminal outcome.** Attempts and retries
   are counted separately (1 success after 4 failures = 1 success, 5 attempts,
   4 retries).
5. **Non-idempotent requests are not retried** unless explicitly permitted
   (`RetryPolicy.retry_non_idempotent` or `Request.idempotent=True`).
6. **Queues, task creation, and memory stay bounded.** Never create a task per
   request; never retain whole runs or full response bodies by default.
7. **Secrets never appear in any serialized output** (logs, events, reports,
   sinks). All such paths go through `redaction.Redactor`.
8. **Isolated throttle scopes never silently merge**; shared scopes stay shared.
9. **No import-time networking or logging configuration.**
10. **Route failures are attributed correctly** — transport/proxy/TLS errors are
    route-attributable (can quarantine); HTTP-status/application errors are not.

If a task seems to require violating one of these, stop and surface the conflict
rather than working around it.

## Authorized-use posture

The library supports **authorized** security testing (throttle-scope validation,
multi-route/IP/credential testing). It must **not** gain offensive capabilities
unrelated to throughput/throttle testing: no credential theft, exploit delivery,
CAPTCHA bypass, stealth/evasion, target discovery, or payload generation. Reject
contributions that add these. See `SECURITY.md` and `docs/legal.md`.

## Known gotchas

- **`ManualClock` inflates reported durations.** In tests using `ManualClock`,
  concurrent virtual `sleep`s accumulate on the shared clock, so `report.elapsed`
  and goodput-per-second are artifacts. Assert on *counts* (completed, attempts,
  outcomes), not wall-clock-derived rates, in clock-driven tests. Engine
  integration tests use a real `MonotonicClock` with tiny sim latencies instead.
- **The `CapacityLimiter` is created inside `run()`**, not `__init__`, because it
  must bind to the running event loop and needs integer `total_tokens`.
- **anyio's pytest plugin** is enabled via `-p anyio` in `addopts`; async tests
  need `pytestmark = pytest.mark.anyio` or the `@pytest.mark.anyio` marker plus
  the `anyio_backend` fixture (defaults to asyncio in `conftest.py`).
- **Controllers receive a float view** of integer knobs via `Controlled.as_float()`;
  the engine rounds back when applying. Don't hand a controller a raw int knob.

## Layout

```
src/goodput/          # the library (see src/goodput/CLAUDE.md)
  control/            # adaptive controllers (AIMD, gradient) + protocol
  routing/            # routes, selectors, health, quarantine
  sinks/              # result sinks (memory, jsonl)
tests/                # pytest suite (see tests/CLAUDE.md)
examples/             # runnable usage examples
docs/                 # concepts, legal, ADRs
ARCHITECTURE.md       # full design + §41 deliverables
```

## Commit / PR conventions

- Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`).
- Update `CHANGELOG.md` under *Unreleased* for user-visible changes.
- Add/extend tests for behavior changes; keep the three checks green.
- Only commit or push when explicitly asked. Branch first if on the default branch.
