# CLAUDE.md — tests

Guidance for the test suite. Read the root `CLAUDE.md` for invariants first.

## Running

```
.venv/Scripts/python.exe -m pytest tests/              # whole suite (123 tests)
.venv/Scripts/python.exe -m pytest tests/test_engine.py -q
.venv/Scripts/python.exe -m pytest "tests/test_x.py::test_name" -v
```

`-p anyio` is already in `addopts` (pyproject), so the anyio pytest plugin loads
automatically. Don't pass it manually.

## Async tests

- Mark async tests with `@pytest.mark.anyio` (per-test) or
  `pytestmark = pytest.mark.anyio` (module-level — used by `test_engine.py`,
  `test_transport_respx.py`, `test_checkpoint_cli.py`).
- `conftest.py` pins `anyio_backend = "asyncio"` for speed. A change that must
  work on Trio too should parametrize the backend locally.

## Determinism rules (important)

- **Use `ManualClock` for unit tests of time-dependent logic** (rate limiter,
  circuit reset, quarantine recovery). Advance time explicitly with
  `clock.advance(seconds)`; never sleep in wall-clock time.
- **Do NOT assert on `report.elapsed_seconds` or goodput-per-second when using
  `ManualClock`** — concurrent virtual sleeps accumulate on the shared clock, so
  those values are artifacts. Assert on counts instead (`completed`,
  `successful`, `attempts`, `retries`, per-route/outcome breakdowns).
- **Engine integration tests use a real `MonotonicClock`** with tiny `SimServer`
  latencies (e.g. `base_latency=0.0001`) so they run in milliseconds and counts
  are deterministic. See `test_engine.py::_run`.
- **Inject `seed=` into `Engine` and `SimTransport`** so RNG-driven choices
  (route selection, backoff jitter) are reproducible.

## The simulation transport (`goodput.sim`)

`SimTransport` + `SimServer` implement the `Transport` protocol with no real
network. Configure `SimServer` for the scenario under test:

- `capacity` — concurrency before latency grows (models a queueing server).
- `rate_limit` / `rate_capacity` — token-bucket 429s with Retry-After.
- `error_rate` — probability of a 500 (driven by injected rng).
- `per_route={...}` on `SimTransport` — independent servers per route id.

For real-HTTP behavior (status/error mapping through actual httpx), use
**RESPX** as in `test_transport_respx.py` (`@respx.mock`), not the sim.

## What each test file covers

| File | Focus |
|------|-------|
| `test_control_mode.py` | authority primitive; Hypothesis property tests for fixed/bounded invariants |
| `test_models.py` | logical-vs-attempt accounting, idempotency inference |
| `test_config.py` | constraint validation, dry-run plan, conflict detection |
| `test_classify.py` | success/throttle/error classification |
| `test_retry_after.py` | Retry-After + RateLimit header parsing (total parsers) |
| `test_retry.py` | retry decisions: idempotency, budget, deadline, backoff |
| `test_ratelimit.py` | token bucket, scoped isolation |
| `test_circuit.py` | breaker state transitions, error weighting |
| `test_stats_redaction.py` | histogram/EWMA/window bounds; secret redaction |
| `test_routing.py` | selectors, quarantine, attribution, scope keying |
| `test_controllers.py` | AIMD/gradient behavior, authority enforcement |
| `test_simulation.py` | closed-loop controller convergence/recovery (deterministic) |
| `test_engine.py` | end-to-end pipeline, accounting, ceilings, authorization, modes |
| `test_transport_respx.py` | real HttpxTransport against mocked network |
| `test_checkpoint_cli.py` | checkpoint/resume, sinks, plugins, CLI |

## Adding tests

- New invariant or behavior → add to the matching file (or a new `test_*.py`).
- Prefer a property test (Hypothesis) when asserting a universal rule (e.g. "no
  proposal sequence changes a FIXED value").
- New controller → add a deterministic scenario to `test_simulation.py`.
- New classifier/sink/selector → unit test the contract; if it touches the
  engine, add an integration test with `SimTransport`.
- Tests may use untyped defs (`mypy` is relaxed for `tests.*` in pyproject) and
  unpacked-but-unused variables (ruff `RUF059` ignored for tests as documentation).
