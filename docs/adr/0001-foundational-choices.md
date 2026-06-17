# ADR 0001 — Foundational technology choices

Status: Accepted · Date: 2026-06-17

## Context

`goodput` must execute very high HTTP volumes, optimize successful goodput around
user-fixed invariants, and remain bounded, typed, and observable, with minimal
required dependencies.

## Decisions

### Transport: HTTPX (+ HTTPCore)

Async, HTTP/2, proxies, source-address binding, and a clean
`AsyncBaseTransport` seam for pluggable routes and a simulation transport. MIT,
actively maintained. One persistent client per route — never per request.

### Concurrency: AnyIO

Structured concurrency, capacity limiters, and cancellation that work on both
asyncio and Trio. Lets us bound task creation and guarantee cleanup.

### Configuration: Pydantic v2 + pydantic-settings

Typed validation, pre-execution contradiction detection, env/file/CLI precedence.

### Authority primitive: `Controlled[T]`

A frozen value with an explicit `ControlMode`. Mutation is impossible for FIXED
and clamped for BOUNDED_ADAPTIVE. Controllers receive only adaptive knobs, so
authority is enforced structurally rather than by convention.

### Statistics: in-house log-bucketed histogram

A fixed-bucket log-linear histogram gives bounded-memory approximate percentiles
with **zero** required dependencies. HDR/t-digest remain optional references.

### Retry & limiter: in-house behind abstractions

Retries are tied to logical-request accounting, idempotency, and route selection,
so Tenacity is a possible plugin, not the core. The limiter is scope-keyed so
state can be shared or isolated for authorized throttle-scope testing.

## Consequences

- Required deps are just `httpx`, `anyio`, `pydantic`, `pydantic-settings`.
- Everything substantial (HTTP/2, SOCKS, Redis, OTel, Prometheus, Parquet, CLI)
  is an optional extra.
- The simulation transport makes controllers and engine invariants testable
  deterministically without networking.

## Environment note

Target Python is `>=3.10` (not `>=3.11` as the brief suggests) so the code runs
and is tested on the development machine. All code is 3.10-compatible and
forward-compatible with 3.11/3.12.
