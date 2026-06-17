# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/), and this project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- GitHub Actions trusted-publishing workflow for releasing `goodput-http` to
  PyPI from GitHub Releases.
- `GoodputController`, a goodput-seeking hill-climbing controller that is now the
  **default** adaptive controller. It maximizes the measured successful-goodput
  signal directly and only backs off on genuine server throttling (HTTP 429),
  remembering the throttling concurrency as a ceiling (TCP `ssthresh`-style) so
  it settles at the sustainable maximum instead of oscillating. Exposed as the
  `goodput` controller plugin entry point.

### Changed

- The engine's default controller is now `GoodputController` instead of
  `AIMDController`. With no configuration at all, the engine raises concurrency
  to the highest level the target sustains, so zero-config runs maximize
  throughput; AIMD/Gradient remain available as opt-in alternatives. This fixes
  pathological backoff on variable-latency third-party APIs, where the previous
  default mistook normal latency variance (and benign 404s) for congestion and
  collapsed concurrency.
- Renamed the published distribution from `goodput` to `goodput-http` while
  keeping the import package as `goodput`.
- Corrected project metadata URLs to point at
  `https://github.com/alimoradics/goodput`.
- Documented the live PyPI package page and clarified the install-vs-import
  naming in the README and project metadata.


## [0.1.0] - 2026-06-17

### Added

- Core domain model with strict logical-request vs. attempt accounting.
- `Controlled[T]` configuration-authority primitive
  (FIXED / ADAPTIVE / BOUNDED_ADAPTIVE / DISABLED / INHERIT).
- Validated `EngineConfig` with pre-execution contradiction detection and a
  dry-run plan renderer.
- Bounded, cancellation-safe execution engine with a closed adaptive control loop.
- AIMD and latency-gradient concurrency controllers with fully auditable decisions.
- Pluggable success / throttle / error classifiers; Retry-After and RateLimit
  header parsing.
- Idempotency-aware retries with retry budgets; circuit breakers.
- First-class routes (direct / source-IP-bound / proxy), route selectors, health
  tracking with quarantine + recovery, and failure attribution.
- Throttle-scope modes (DECLARED / SHARED / ISOLATED_FOR_TEST / INFERRED / CUSTOM).
- Bounded-memory streaming statistics (log-bucketed histogram, EWMA, rolling window).
- Secret redaction across logs, events, reports, and sinks.
- Result sinks (bounded memory, JSONL) with explicit failure policies.
- Checkpoint + resume; entry-point plugin registry.
- `argparse`-based CLI (`validate` / `run` / `plugins` / `version`).
- Deterministic simulation transport and controller simulations.
- 120+ unit, property, integration, and simulation tests.

[Unreleased]: https://github.com/alimoradics/goodput/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/alimoradics/goodput/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/alimoradics/goodput/releases/tag/v0.1.0
