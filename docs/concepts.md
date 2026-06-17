# Concepts

## Goodput vs. everything else

**Goodput** is the rate of *terminally successful logical requests* per unit
time. It is deliberately distinct from total attempts, retries, offered load,
tasks created, connections opened, HTTP/2 streams, bytes transferred, or requests
started. `goodput` optimizes goodput by default.

## Logical requests vs. attempts

A **logical request** is one unit of work that terminates in exactly one outcome
(success / failure / throttled / cancelled / expired / dead-lettered). It may
involve several **attempts** (retries). If a logical request succeeds on its 5th
attempt, `goodput` reports **one** success, **five** attempts, and **four**
retries — never five successes.

## Optimizer authority (`Controlled`)

Every tunable knob declares whether the optimizer may change it:

| Helper | Mode | Optimizer may change? |
|--------|------|-----------------------|
| `fixed(v)` | FIXED | Never |
| `adaptive()` | ADAPTIVE | Yes (within engine safety ceilings) |
| `bounded_adaptive(min, max)` | BOUNDED_ADAPTIVE | Yes, clamped to `[min, max]` |
| `disabled()` | DISABLED | Capability off |
| `inherit()` | INHERIT | Value from a broader scope |

The rule is **structural**: controllers are only handed adaptive knobs, and a
knob's `propose()` refuses to mutate a FIXED value. When a fixed value causes
problems, the engine preserves it, adapts only what it may, emits a constraint
event, and reports the issue — it never silently overrides you.

## Concurrency vs. rate

- **Concurrency** = how many logical requests are in flight at once
  (`global_concurrency`, enforced by a capacity limiter).
- **Rate** = how many requests *start* per second (`request_rate`, enforced by a
  token bucket). These are independent dimensions and have separate knobs.

## Operating modes

- **MANUAL** — follow configured values exactly; only measure.
- **ASSISTED** — measure and recommend changes, but never apply them.
- **ADAPTIVE** — automatically change only ADAPTIVE / BOUNDED_ADAPTIVE knobs.
- **EXPERIMENTAL** — run controlled comparisons within all fixed constraints,
  bounds, authorization scope, and ceilings.

## Hard constraints vs. preferences

Hard constraints (exact route counts, ceilings, fixed concurrency) can never be
violated. Preferences (prefer direct routes, lower latency, fewer retries)
influence optimization but may be traded off. The optimizer never reinterprets a
hard constraint as a preference.

## Throttle-scope modes

`DECLARED / SHARED / ISOLATED_FOR_TEST / INFERRED / CUSTOM` control whether
limiter and circuit state is shared across routes/credentials/IPs or kept
isolated. `goodput` never merges isolated scopes when you ask for isolation, and
reports inference with confidence and limitations — never as proof.

## Route health & failure attribution

Connection / DNS / TLS / proxy / timeout failures are **route-attributable** and
can quarantine a route. HTTP status and application failures are **not** — a
target-wide outage will not quarantine one healthy route, and a proxy-auth error
will not penalize the origin.
