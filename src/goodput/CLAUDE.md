# CLAUDE.md — src/goodput

Module-level guidance for the library source. Read the root `CLAUDE.md` first for
the invariants and toolchain; this file maps the modules and their contracts.

## Dependency direction

Keep imports flowing one way to avoid cycles. Rough layers (low → high):

```
exceptions, clock, redaction, stats, models, control_mode   (leaf primitives)
        │
retry_after, classify, ratelimit, circuit, retry, scope, events
        │
routing/ (route → health → selector), control/ (base → aimd/gradient)
        │
transport, sources, report, sinks/, checkpoint, plugins
        │
engine  ──►  api  ──►  __init__ (public surface),  cli
        │
sim  (test/simulation transport; depends on transport+routing, used by tests)
```

`engine.py` is the only module that wires everything together. Do not import
`engine` from lower layers. `config.py` sits beside the leaf layer (it depends on
`control_mode`, `circuit`, `retry`) and is imported widely.

## Module responsibilities (contracts)

- **`control_mode.py`** — the authority primitive `Controlled[T]` and the
  `fixed/adaptive/bounded_adaptive/disabled/inherit` constructors. **This is the
  most important file in the project.** `Controlled` is a frozen dataclass;
  "changing" a value calls `.propose()` which returns `(new, accepted, reason)`
  and *refuses* to mutate FIXED/DISABLED/INHERIT. `.as_float()` widens int knobs
  for controllers. Never add a mutation path that bypasses `.propose()`.
- **`models.py`** — `Request` (immutable template), `LogicalRequest`,
  `AttemptRecord`, `LogicalResult`, `Outcome`, `ErrorClass`, `ThrottleSignal`,
  `Classification`. `LogicalResult.retry_count == attempt_count - 1`. Idempotency
  is resolved by `Request.is_idempotent()` (explicit override, else method).
- **`config.py`** — `EngineConfig` (pydantic v2, `extra="forbid"`),
  `Objective`/`Mode`/`ThrottleScopeMode` enums, `SafetyCeilings`,
  `AuthorizationContext`. `validate_constraints()` returns a `ValidationPlan`
  with pre-execution conflict detection and a `render()` dry-run report. Add new
  contradiction checks here, not in the engine.
- **`classify.py`** — `Classifiers` bundle (success/throttle/error) over a
  transport-agnostic `ResponseView`. Defaults: 2xx success, 429/Retry-After/
  exhausted-RateLimit throttle, 5xx retryable, 4xx not. Custom classifiers plug
  in via `Classifiers.build(...)`.
- **`retry.py` / `retry_after.py`** — `decide_retry()` is pure and takes injected
  `rng` (no internal randomness — the engine owns the RNG for determinism).
  `RetryBudget` bounds amplification. `retry_after.py` parsers are total (never
  raise; return `None` on malformed input).
- **`ratelimit.py`** — `TokenBucket` (clock-injected, weighted costs) and
  `ScopedRateLimiter` keyed by scope string. Rate ≠ concurrency: this is pacing
  only. Isolation is achieved purely by giving distinct keys.
- **`circuit.py`** — `CircuitBreaker` (CLOSED/OPEN/HALF_OPEN) + `CircuitRegistry`.
  Throttles count toward opening by default; auth errors do not.
- **`routing/`** — see below.
- **`control/`** — see below.
- **`transport.py`** — `Transport` protocol + `HttpxTransport` (one persistent
  `AsyncClient` **per route**, never per request). `_map_httpx_error()` maps
  exceptions to `ErrorClass`. `AttemptOutcome` carries a `ResponseView`.
- **`scope.py`** — `make_scope_resolver(mode)` returns `(Request, Route) -> str`.
  ISOLATED_FOR_TEST keys by route+credential+IP; SHARED uses one key; DECLARED
  keys per origin. `_host_of()` is reused by the engine's authorization check.
- **`engine.py`** — the orchestrator: bounded pipeline, permit accounting,
  control loop, watchdog, checkpoint integration. Structured-concurrency: an
  inner task group runs producer+workers; when it drains, the outer group's
  background loops are cancelled.
- **`report.py`** — `MetricsAccumulator` (incremental, bounded) → `Report`.
  Strictly separates logical-request counts from attempt counts.
- **`stats.py`** — bounded-memory `LogHistogram`, `EwmaRate`, `RollingWindow`,
  and `ExactQuantiles` (small workloads only).
- **`events.py`** — failure-isolated synchronous `EventBus`. Subscribers can't
  crash the engine. Event `data` must already be redaction-safe.
- **`redaction.py`** — the single `Redactor`. All serialization paths use it.
- **`sinks/`**, **`checkpoint.py`**, **`plugins.py`**, **`cli.py`**, **`api.py`**,
  **`sim.py`** — see their docstrings; `sim.py` is the deterministic test server.

## routing/

- **`route.py`** — `Route` (id, kind, proxy_url, local_address, weight, per-route
  `Controlled` concurrency) and `RoutePool` (with `active_count` authority). A
  FIXED `active_count` means "keep exactly N active whenever possible."
- **`health.py`** — `RouteHealthTracker`. `_is_route_attributable()` decides
  whether a failure can quarantine a route (transport-level: yes; HTTP/app: no).
  This distinction is a hard requirement — do not blur it.
- **`selector.py`** — selectors take an injected `rng` (0..1) for determinism and
  only choose among `health.is_available()` routes. They never change the route
  set or active count.

## control/

- **`base.py`** — `Sample` (observations), `Decision` (auditable record),
  `Controller` protocol, and `make_decision()` which routes a proposal through
  the knob's `.propose()` so authority/bounds are always enforced — even a buggy
  controller cannot exceed bounds or move a FIXED knob.
- **`aimd.py`** — additive-increase/multiplicative-decrease with a Vegas-style
  min-latency baseline and post-decrease cooldown (anti-oscillation).
- **`gradient.py`** — smoothed latency-gradient controller.

When adding a controller: implement `decide(knob, sample) -> (knob, Decision)`,
always go through `make_decision()`, register it under the `goodput.controllers`
entry point in `pyproject.toml`, and add a simulation test.

## Style

- `from __future__ import annotations` at the top of every module; prefer
  `X | None` over `Optional[X]` (ruff enforces).
- Full type hints; `mypy --strict` must pass on `src`. Avoid `# type: ignore`
  except the few documented spots (pydantic field variance, optional `tomli`).
- Match the existing docstring density: each module opens with a docstring citing
  the relevant brief section(s); public classes/functions are documented.
- No new required dependencies. Substantial integrations go behind extras in
  `pyproject.toml` and import lazily inside functions.
