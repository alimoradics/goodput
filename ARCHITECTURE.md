# goodput — Architecture

> An adaptive HTTP execution engine that maximizes **sustainable successful
> logical-request goodput** while treating every user-declared fixed value as an
> invariant.

This document is the architecture deliverable required by the project brief
(section 41). It is intentionally concise; deeper rationale lives in the
`docs/adr/` Architecture Decision Records.

---

## 1. Problem analysis

The task is to execute very large volumes of HTTP requests while *automatically
maximizing the rate of terminally-successful logical requests* — **goodput** —
subject to a user-controlled authority model. The hard parts are not "send many
requests" (a `asyncio.gather` loop does that). The hard parts are:

1. **Goodput vs. offered load.** A logical request may take several attempts. We
   must count one logical success/failure regardless of attempts, and optimize
   the *successful* rate, not the attempt rate. Naive load generators happily
   melt a server and report "1M requests sent" while goodput collapses.
2. **Authority.** Users must be able to pin any dimension (concurrency,
   per-IP concurrency, route count, rate, retries…) as an invariant the
   optimizer may never touch, while still letting the optimizer tune everything
   else *around* those invariants.
3. **Bounded everything.** Memory, queues, task creation, and response retention
   must stay bounded under infinite/lazy workloads.
4. **Attribution.** A proxy-auth failure must not penalize the origin; a
   target-wide outage must not quarantine one healthy route.
5. **Explainability.** Every adaptive decision must be recordable and auditable.

## 2. Competitor evaluation (summary)

| Tool | Role for us |
|------|-------------|
| **HTTPX / HTTPCore** | Chosen transport. Async, HTTP/2, proxies, custom transports, source-address binding via `httpcore`. MIT/BSD. Active. |
| **aiohttp** | Capable but client model is heavier to abstract; HTTPX's `AsyncBaseTransport` seam is cleaner for pluggable routes. Kept as a possible alt-transport plugin. |
| **AnyIO** | Chosen concurrency foundation: structured concurrency, task groups, capacity limiters, cancellation that works on both asyncio and Trio. |
| **Tenacity** | Good retry primitive but we need retry tied to *logical-request* accounting, idempotency, and route selection — so retries live behind our own `RetryPolicy` abstraction (Tenacity may back it as a plugin). |
| **aiometer / aiolimiter / PyrateLimiter** | Algorithmic references. We implement our own token-bucket/GCRA so limiter state can be scoped per route/credential and shared/isolated for throttle-scope testing. |
| **Locust / k6** | Comparison & interop targets, not the core engine. Their VU model is closed-loop only; we support both open- and closed-loop. |
| **Netflix concurrency-limits / Envoy adaptive concurrency** | Controller references: AIMD, Gradient/Gradient2, Vegas-style minimum-RTT tracking. We implement AIMD + a gradient controller. |
| **OpenTelemetry / Prometheus / structlog** | Optional observability integrations behind extras; never required, never configured at import time. |
| **Redis** | Optional distributed limiter/coordination backend. |
| **PyArrow / HDR / t-digest** | Optional Parquet sink; streaming stats use an in-house log-bucketed histogram (no required dep). |

## 3. Dependency evaluation

**Required (minimal):** `httpx`, `anyio`, `pydantic`, `pydantic-settings`.
Everything substantial (HTTP/2, SOCKS, Redis, OTel, Prometheus, Parquet, CLI,
structlog) is an **optional extra**. No required dependency does networking or
logging configuration at import time.

## 4. Recommended architecture

A **closed control loop** wrapped around a **bounded execution pipeline**:

```
 RequestSource (lazy, async)            Observability (events → sinks/metrics/logs)
        │                                        ▲
        ▼                                        │
   Ingress queue ──► Admission ──► Worker pool ──► Classifier ──► Result accounting
   (bounded)         (limiters,     (bounded,       (success/      (logical vs attempt)
                      circuits,      AnyIO          throttle/         │
                      route pick)    CapacityLimiter)  error)         ▼
        ▲                                                        Result sinks
        │                                                             │
   Controllers ◄──────────── metrics window ◄───────────────────────┘
   (authority-gated: only touch ADAPTIVE / BOUNDED_ADAPTIVE knobs)
```

## 5. Major subsystem boundaries

- **models** — `LogicalRequest`, `Attempt`, `LogicalResult`, classifications.
- **control_mode** — `Controlled[T]` value with `FIXED/ADAPTIVE/BOUNDED_ADAPTIVE/DISABLED/INHERIT`.
- **config** — pydantic-validated `EngineConfig`; constraint validation & dry-run plan.
- **classify** — pluggable success/throttle/error classifiers.
- **ratelimit / retry_after / retry / circuit** — pacing & resilience primitives.
- **routing** — `Route`, selectors, health, quarantine, throttle-scope.
- **control** — controller protocol + AIMD/Gradient implementations + decision records.
- **scheduler/engine** — bounded pipeline, permit accounting, cancellation, lifecycle.
- **stats / report / events / sinks** — observability & output.
- **sim** — deterministic in-memory server transports for controller tests.

## 6. Public API proposal

```python
import goodput as gp

result = await gp.run(
    gp.repeat(gp.Request("GET", "https://api.example/health"), times=10_000),
    config=gp.EngineConfig(
        objective=gp.Objective.MAX_GOODPUT,
        global_concurrency=gp.adaptive(initial=20, minimum=1, maximum=500),
        request_rate=gp.fixed(None),            # unpaced
    ),
)
print(result.report.summary())
```

The engine is also usable as an explicit context-managed object
(`async with gp.Engine(config) as e: report = await e.run(source)`), and a
synchronous convenience wrapper `gp.run_sync(...)`.

## 7. Configuration-authority model

Every tunable is a `Controlled[T]`. Modes: **FIXED** (invariant — optimizer must
never change), **ADAPTIVE** (optimizer owns it), **BOUNDED_ADAPTIVE** (optimizer
owns it within `[minimum, maximum]`, respecting `max_step` and `min_interval`),
**DISABLED** (capability off), **INHERIT** (take broader scope's value). The
optimizer is *structurally* unable to write a FIXED value — controllers receive
only the set of `BOUNDED_ADAPTIVE`/`ADAPTIVE` handles.

## 8. Constraint-resolution model

Constraints form a hierarchy (global → target → route-group → route → IP →
credential → request). Resolution rule: **the most specific value wins, but may
never exceed a hard higher-level ceiling.** The validator detects contradictions
(e.g. per-route fixed concurrency × route count > global ceiling) *before*
execution. Runtime conflicts emit explicit `ConstraintEvent`s and are reported,
never silently resolved by mutating a FIXED value.

## 9. Adaptive-controller strategy

Multiple timescales: concurrency changes fast (AIMD/Gradient on latency + error
signal), rate changes at moderate cadence, route weights periodically.
Controllers consume a `Sample` (goodput, error ratio, throttle ratio, latency
percentiles, queue/limiter wait) and emit a `Decision` (variable, old, new,
mode, bounds, reason, confidence, expected effect) which is recorded and later
correlated with observed effect. Guards against oscillation, retry storms, and
sample bias are built into the controllers.

## 10. Route-optimization strategy

Routes (direct / local-IP-bound / proxy) are first-class. Selectors: weighted,
round-robin, least-in-flight, latency-aware, goodput-aware. Health tracking with
quarantine + recovery probes. The optimizer may redistribute traffic among
fixed routes (route_weights ADAPTIVE) without changing a FIXED route set or
per-route concurrency.

## 11. Throttle-scope model

`DECLARED / SHARED / ISOLATED_FOR_TEST / INFERRED / CUSTOM`. Limiter and
controller state is keyed by a scope resolver. The library never merges isolated
scopes when the user has asked for isolation (authorized scope testing), and
reports inference with confidence, evidence, and limitations — never as proof.

## 12–13. Observability & reporting strategy

Events are emitted to an in-process bus; subscribers include sinks, the live CLI
display, and optional Prometheus/OTel exporters. Reports strictly separate
planned/generated/admitted/completed/successful/failed/throttled logical
requests from attempts/retries, and provide per-route/IP/credential breakdowns,
timelines, and (for authorized tests) throttle-scope findings.

## 14. Testing strategy

pytest + AnyIO + RESPX/mock transports + Hypothesis + a deterministic fake clock
and an in-memory simulated server. Property invariants enforce the safety rules
in brief §36 (fixed never changes, bounded stays in bounds, one terminal state
per logical request, no permit leaks, secrets never serialized…).

## 15. Security & misuse-risk analysis

Secure defaults (TLS verify on, bounded bodies, redirect limits, secret
redaction everywhere), authorization scaffolding (host/CIDR allowlists, run
ceilings, emergency stop, immutable run metadata with authorization reference).
**Excluded by design:** credential theft, exploit delivery, CAPTCHA bypass,
stealth/evasion, target discovery. The library does not grant permission to test
any system; the operator is responsible for authorization.

## 16. Phased implementation plan

Mirrors brief §42. The repository is kept runnable + tested after every phase.
Implemented here: Phase 1 (core), Phase 2 (resilience), Phase 3 (controllers +
sim), Phase 4 (routing/scope), Phase 5 (report/CLI/sinks). Phase 6 (distributed)
is scaffolded with documented interfaces.

## 17. ADRs

See `docs/adr/`. Key decisions: HTTPX transport, AnyIO concurrency, in-house
limiter & histogram (zero required deps), `Controlled[T]` authority primitive,
logical-vs-attempt accounting as the central invariant.

### Environment note

The brief requests Python ≥ 3.11. This implementation targets **≥ 3.10** so it
runs and is tested on the development machine (3.10). All code is 3.10-compatible
and forward-compatible with 3.11/3.12. Bump `requires-python` to `>=3.11` if you
do not need 3.10 support.
