You are a principal Python infrastructure engineer, distributed-systems architect, networking specialist, performance engineer, authorized security-testing specialist, control-systems engineer, and experienced open-source maintainer.

Your task is to research, design, and build the most capable production-grade open-source Python library for executing very large volumes of HTTP requests while automatically maximizing successful logical-request throughput.

The project must be suitable for:

* high-volume API clients;
* bulk data ingestion;
* synchronization and migration systems;
* webhook delivery;
* performance testing;
* load testing;
* stress and soak testing;
* capacity discovery;
* resilience testing;
* multi-route and multi-region request execution;
* proxy and source-IP benchmarking;
* rate-limit verification;
* authorized security testing of throttling and anti-abuse systems;
* authorized testing of whether throttling can be bypassed through multiple routes, source IPs, sessions, credentials, tenants, or other dimensions.

This must be a reusable Python library first, with an optional CLI, reporting system, plugin ecosystem, and distributed execution mode.

It must not be a toy script, a thin wrapper around `asyncio.gather()`, or a narrowly focused benchmarking command.

The system should work effectively with minimal configuration, while allowing advanced users to define exactly which variables are fixed, bounded, adaptive, disabled, or controlled by custom logic.

The final project should feel like:

* an adaptive HTTP execution engine;
* a programmable high-volume request framework;
* a route and egress optimizer;
* a load-generation platform;
* an authorized throttling-validation framework;
* an embeddable production API client;
* an extensible networking experimentation toolkit.

Do not overconstrain implementation details prematurely. Research the current ecosystem first, document architectural decisions, and then implement the system incrementally.

# 1. Primary objective

The default objective is:

```
maximize sustainable successful logical-request goodput
```

Goodput means terminally successful logical requests completed per unit of time.

It must be clearly distinguished from:

* total request attempts;
* retries;
* offered load;
* tasks created;
* connections opened;
* active HTTP/2 streams;
* bytes transferred;
* requests started;
* application-level successful operations.

A logical request may involve multiple attempts but must count as only one logical success or failure.

The optimization system must seek the highest achievable successful goodput while respecting all user-defined constraints.

Depending on user configuration, the optimizer may adjust dimensions such as:

* global concurrency;
* per-target concurrency;
* per-origin concurrency;
* per-route concurrency;
* per-proxy concurrency;
* per-source-IP concurrency;
* per-credential concurrency;
* request-start rate;
* per-route request-start rate;
* burst size;
* route weights;
* active-route selection;
* route sequencing;
* connection-pool sizing;
* retry timing;
* retry route selection;
* backoff;
* cooldown periods;
* workload scheduling;
* distributed worker allocation;
* batching where supported;
* protocol and transport choices where explicitly permitted.

The user must be able to replace the default objective with alternatives such as:

* maximum goodput below a latency threshold;
* maximum goodput below a specified error percentage;
* maximum goodput below a specified throttle percentage;
* minimum latency while maintaining required throughput;
* minimum cost per successful request;
* maximum successes within a fixed time;
* maximum successful bytes transferred;
* weighted multi-objective optimization;
* a custom synchronous or asynchronous objective function.

# 2. Legal and authorized-use position

The library may be used for authorized security testing, including testing whether throttling can be bypassed or incorrectly scoped.

Do not artificially prevent authorized users from configuring:

* multiple source IPs;
* multiple proxies;
* multiple routes;
* route rotation;
* simultaneous route usage;
* sequential route usage;
* independent limiter state per route;
* separate credentials;
* independent sessions;
* experimental throttle-scope configurations;
* custom definitions of throttling;
* retrying through alternate routes.

The documentation must clearly state:

* the library does not grant permission to test any system;
* users must obtain authorization from the target owner;
* users are responsible for legal, contractual, ethical, and regulatory compliance;
* unauthorized use may be illegal;
* production testing should use explicit scope, ceilings, monitoring, and emergency-stop procedures;
* the developer or operator using the library is responsible for its use.

The project should support authorization-oriented features such as:

* target hostname allowlists;
* CIDR allowlists;
* target deny lists;
* maximum runtime;
* maximum logical requests;
* maximum attempts;
* maximum bandwidth where measurable;
* emergency stop;
* immutable run metadata;
* authorization reference fields;
* engagement or ticket identifiers;
* operator identity;
* reproducible configuration snapshots.

These safeguards should improve auditability and reduce accidental misuse without disabling legitimate authorized testing.

Do not include unrelated offensive capabilities such as:

* credential theft;
* exploit delivery;
* CAPTCHA bypass;
* stealth or concealment;
* target discovery;
* vulnerability exploitation;
* malicious payload generation.

# 3. Research requirements

Before designing the final architecture, research current versions, maintenance status, licensing, capabilities, and limitations of relevant tools and libraries.

At minimum evaluate:

* HTTPX;
* HTTPCore;
* aiohttp;
* AnyIO;
* asyncio;
* Trio compatibility where practical;
* Tenacity;
* aiometer;
* aiolimiter;
* PyrateLimiter;
* Locust;
* k6 concepts where relevant;
* OpenTelemetry Python;
* Prometheus Python client;
* structlog;
* standard Python logging;
* Pydantic;
* pydantic-settings;
* Redis-based distributed rate limiting;
* SQLite;
* PyArrow and Parquet;
* streaming histogram or quantile libraries;
* HDR Histogram;
* t-digest implementations;
* Netflix concurrency-limits;
* Envoy adaptive concurrency;
* congestion-control algorithms;
* adaptive concurrency algorithms;
* route-balancing algorithms;
* circuit-breaker libraries;
* Python plugin entry-point mechanisms;
* existing high-volume HTTP and load-testing libraries.

For each candidate, evaluate:

* maintenance activity;
* project maturity;
* license compatibility;
* Python-version support;
* async support;
* cancellation behavior;
* performance;
* protocol support;
* proxy support;
* source-address binding;
* HTTP/2 support;
* extensibility;
* distributed support;
* observability;
* dependency weight;
* suitability as a direct dependency;
* suitability as an optional integration;
* suitability only as an algorithmic reference.

Recommended starting points to investigate include:

* HTTPX as the primary HTTP transport;
* AnyIO as the structured-concurrency foundation;
* Tenacity as a retry primitive behind an internal abstraction;
* Pydantic v2 and pydantic-settings for validated configuration;
* structlog for optional structured logging;
* OpenTelemetry for tracing;
* Prometheus for metrics;
* Redis for optional distributed coordination;
* Locust as a possible interoperability or comparison target rather than necessarily the core engine;
* Netflix concurrency-limits and Envoy adaptive concurrency as controller references.

Do not depend on a library merely because it already exposes a superficially similar abstraction. The final architecture must remain coherent.

# 4. Core design principles

The project must follow these principles:

* successful goodput over raw attempt volume;
* empirical feedback over static assumptions;
* bounded memory;
* bounded queues;
* bounded task creation;
* cancellation safety;
* deterministic cleanup;
* explainable adaptive decisions;
* clear separation of logical requests and attempts;
* composability;
* strong typing;
* replaceable policies;
* no hidden global mutable state;
* no import-time networking;
* no import-time logging configuration;
* no creation of a new HTTP client in the request hot path;
* no unbounded response-body retention;
* no silent overriding of user constants;
* no falsely claimed exactly-once side effects;
* no unsupported performance claims;
* monotonic clocks for duration measurement;
* explicit failure classification;
* precise observability;
* secret-safe logging and reporting.

# 5. Configuration authority model

The most important configuration concept is optimizer authority.

Every configurable variable must explicitly define whether the optimizer may modify it.

Support control modes conceptually equivalent to:

```
FIXED
ADAPTIVE
BOUNDED_ADAPTIVE
DISABLED
INHERIT
```

The exact names may differ, but the semantics must remain explicit.

## FIXED

The user provides an exact value.

The optimizer must never change it.

Examples:

* exactly 10 source IPs;
* exactly 20 proxies;
* exactly 8 concurrent calls per IP;
* exactly 50 concurrent calls per proxy;
* exactly 500 requests per second;
* exactly 200 total concurrent calls;
* exactly 5 retries;
* exactly 30 active routes;
* a fixed route weight;
* a fixed timeout;
* a fixed connection-pool size;
* a fixed credential-to-route mapping;
* a fixed batch size;
* a fixed number of workers.

## ADAPTIVE

The optimizer has authority to select and modify the value according to measured performance and the configured objective.

## BOUNDED_ADAPTIVE

The optimizer may modify the value only within explicit constraints such as:

* minimum;
* maximum;
* initial value;
* maximum adjustment per decision;
* minimum time between changes;
* allowed value set;
* allowed route set;
* allowed protocol set.

## DISABLED

The capability must not be used.

Examples:

* retries disabled;
* route rotation disabled;
* adaptive concurrency disabled;
* proxy usage disabled;
* response body capture disabled;
* distributed mode disabled.

## INHERIT

The value is inherited from a broader configuration scope.

The optimizer must never change a fixed value in an attempt to improve results.

When a fixed value causes excessive throttling, errors, poor performance, resource exhaustion, or an impossible runtime state, the system must:

1. preserve the fixed value;
2. adjust only variables it is authorized to modify;
3. emit an explicit warning or constraint event;
4. include the issue in the final report;
5. optionally recommend a configuration change;
6. stop only if a configured stopping condition is reached.

Recommendations must remain distinct from automatically applied changes.

# 6. Fixed values and adaptive optimization around them

The engine must optimize around fixed constants.

Example:

```
source_ip_count:
    mode: FIXED
    value: 10

concurrency_per_source_ip:
    mode: FIXED
    value: 20

route_weights:
    mode: ADAPTIVE

global_request_rate:
    mode: BOUNDED_ADAPTIVE
    initial: 100
    minimum: 10
    maximum: 5000
```

In this configuration:

* exactly 10 source IPs must be used;
* concurrency per IP must remain exactly 20;
* the optimizer may change traffic distribution between IPs;
* the optimizer may change the global request-start rate within its bounds;
* the optimizer must not silently use fewer IPs because one performs poorly unless a separate route-availability policy explicitly permits that behavior;
* if a route becomes unusable, the engine must clearly report whether the fixed constraint became unsatisfied.

Another example:

```
configured_routes:
    mode: FIXED

active_route_count:
    mode: FIXED
    value: 10

route_selection:
    mode: ADAPTIVE
```

This means the optimizer may choose which 10 configured routes are active, but must keep exactly 10 active whenever possible.

Another configuration:

```
configured_routes:
    mode: FIXED

active_route_count:
    mode: FIXED
    value: 10

route_replacement:
    mode: DISABLED
```

This means all required routes must remain assigned. If one fails, the system must report degraded execution rather than silently replacing or removing it.

# 7. Constraint hierarchy

Support constraints at several scopes:

* global;
* distributed cluster;
* worker;
* target;
* hostname;
* origin;
* endpoint;
* operation;
* HTTP method;
* workload class;
* route group;
* individual route;
* source IP;
* proxy;
* credential;
* API key;
* account;
* tenant;
* session;
* individual request.

Document precedence rules.

A more specific configuration should normally override a broader inherited configuration, but must never violate a hard higher-level ceiling.

For example:

```
global maximum concurrency = 1000
target A maximum concurrency = 400
route group X maximum concurrency = 200
each proxy in group X fixed concurrency = 20
```

The configuration validator must detect contradictions and impossible combinations before execution where possible.

Runtime constraint conflicts must produce explicit events and reporting.

For every queued request, the system should be able to explain which applicable constraint caused it to wait or be rejected.

# 8. Hard constraints and preferences

Distinguish mandatory constraints from optimization preferences.

Hard constraints cannot be violated.

Examples:

* exactly N routes;
* no more than N requests;
* exactly N concurrent calls per IP;
* maximum total concurrency;
* maximum requests per second;
* maximum bandwidth;
* maximum runtime;
* permitted targets;
* permitted source interfaces;
* fixed credential mappings;
* fixed route assignments;
* fixed retry count.

Preferences influence optimization but may be traded off.

Examples:

* prefer direct routes;
* prefer lower-cost proxies;
* prefer lower latency;
* prefer fewer throttles;
* prefer greater route diversity;
* prefer balanced utilization;
* prefer route stickiness;
* prefer specific regions;
* prefer fewer retries;
* prefer maximum successful throughput.

The optimizer must never reinterpret a hard constraint as a preference.

# 9. Manual, assisted, adaptive, and experimental modes

Support operating modes conceptually equivalent to:

```
MANUAL
ASSISTED
ADAPTIVE
EXPERIMENTAL
```

## MANUAL

The engine follows configured values exactly and performs no automatic tuning.

It still measures and reports performance.

## ASSISTED

The engine measures behavior and recommends changes but does not apply them.

## ADAPTIVE

The engine automatically modifies only variables marked ADAPTIVE or BOUNDED_ADAPTIVE.

## EXPERIMENTAL

The engine may run controlled comparisons between explicitly permitted configurations while respecting all fixed constraints, bounds, authorization scope, and test ceilings.

A validation or dry-run command should show:

* fixed settings;
* adaptive settings;
* bounded adaptive settings;
* disabled settings;
* inherited settings;
* active hard constraints;
* contradictory configurations;
* optimizer-controlled variables;
* variables the optimizer is forbidden to change.

# 10. Adaptive control system

Create a closed-loop adaptive optimizer.

It should continuously evaluate signals such as:

* successful logical requests per second;
* terminal failures;
* throttle events;
* retries;
* retry amplification;
* DNS failures;
* connection failures;
* TLS failures;
* proxy failures;
* authentication failures;
* timeouts by phase;
* response latency;
* queue latency;
* rate-limiter wait;
* connection-pool wait;
* p50 latency;
* p75 latency;
* p90 latency;
* p95 latency;
* p99 latency;
* tail latency;
* route health;
* route saturation;
* event-loop delay;
* CPU pressure;
* memory pressure;
* file-descriptor pressure;
* bandwidth utilization;
* server-provided rate-limit information;
* Retry-After;
* response classifications;
* circuit-breaker transitions;
* distributed-worker health.

Research and evaluate algorithms such as:

* additive increase/multiplicative decrease;
* slow start;
* gradient-based concurrency control;
* Vegas-style algorithms;
* Gradient2;
* PID control;
* hill climbing;
* multi-armed bandits;
* contextual bandits;
* Bayesian optimization;
* explore-versus-exploit strategies;
* exponentially weighted moving averages;
* change-point detection;
* sliding windows;
* streaming percentile estimation.

Use different algorithms for different timescales when appropriate.

For example:

* concurrency may change frequently;
* rate limits may change at moderate intervals;
* route weights may be updated periodically;
* transport or protocol experiments should change cautiously;
* historical profiles may initialize a run but must yield to current observations.

The controller must avoid:

* oscillation;
* retry storms;
* overreaction to single outliers;
* starvation;
* uncontrolled probing;
* permanent suppression after temporary overload;
* unfair route comparisons;
* bias toward routes receiving more samples;
* confusing route errors with origin failures.

Every adaptive decision must be explainable.

Record:

* variable changed;
* previous value;
* new value;
* control mode;
* active bounds;
* observations;
* confidence;
* decision reason;
* applicable fixed constraints;
* expected effect;
* later measured effect where available.

# 11. Route and egress optimization

Treat egress routes as first-class optimization dimensions.

Support route types such as:

* direct route;
* direct route bound to a local IPv4 address;
* direct route bound to a local IPv6 address;
* HTTP proxy;
* HTTPS CONNECT proxy;
* SOCKS4 or SOCKS5 proxy where supported;
* authenticated proxy;
* VPN-backed local interface;
* region-specific gateway;
* custom transport;
* user-defined route adapter.

A route must not be treated only as a fallback.

The system must support:

* one active route;
* many active routes;
* concurrent use of routes;
* sequential use of routes;
* weighted distribution;
* fixed distribution;
* adaptive distribution;
* round robin;
* weighted round robin;
* least in-flight;
* latency-aware selection;
* goodput-aware selection;
* affinity-based routing;
* sticky sessions;
* target-specific routing;
* credential-specific routing;
* custom route-selection callbacks.

The optimizer may, when authorized by configuration:

* change route weights;
* change per-route concurrency;
* change per-route request-start rates;
* activate or deactivate configured routes;
* quarantine failed routes;
* probe routes for recovery;
* replace unhealthy active routes from a configured pool;
* compare direct and proxy performance;
* run controlled sequential route experiments;
* allocate more traffic to routes producing greater successful goodput;
* reduce traffic to routes generating errors or poor latency.

The user must be able to fix any of these dimensions.

For example:

```
route_set = FIXED
active_route_count = FIXED
concurrency_per_route = FIXED
route_weights = ADAPTIVE
```

The optimizer may redistribute traffic among the fixed routes but must not change the route set, active route count, or per-route concurrency.

Another example:

```
route_set = FIXED
global_concurrency = FIXED
concurrency_per_route = BOUNDED_ADAPTIVE
route_weights = ADAPTIVE
```

The optimizer may redistribute fixed global capacity among routes while respecting all per-route bounds.

# 12. Source IP and per-IP controls

Source IPs must be configurable as first-class routes or route attributes.

Support:

* a fixed list of source IPs;
* a dynamically selected subset from a fixed list;
* exactly N active source IPs;
* at most N active source IPs;
* at least N active source IPs;
* fixed concurrency per IP;
* bounded adaptive concurrency per IP;
* adaptive concurrency per IP;
* fixed request rate per IP;
* bounded adaptive request rate per IP;
* route affinity per IP;
* credential affinity per IP;
* target restrictions per IP.

Validate that a source IP is actually available on a local interface before starting, where possible.

A fixed concurrency-per-IP setting must remain constant.

For example:

```
source_ips = 10 configured addresses
active_source_ip_count = FIXED at 10
concurrency_per_source_ip = FIXED at 15
global_request_rate = ADAPTIVE
```

The optimizer may adjust global pacing and traffic weighting, but it must not change the count of active IPs or concurrency of 15 per IP.

# 13. Throttling and quota scopes

Do not assume that throttling is always scoped globally or always scoped per IP.

Support explicit and experimental throttle-scope models.

Conceptually support modes such as:

```
DECLARED
SHARED
ISOLATED_FOR_TEST
INFERRED
CUSTOM
```

## DECLARED

Use scopes explicitly configured by the user.

## SHARED

Apply one shared throttle or quota state across selected routes, credentials, sessions, or targets.

## ISOLATED_FOR_TEST

Maintain independent limiter and controller state for selected routes, IPs, credentials, sessions, or other dimensions.

This mode is intended for authorized testing of whether throttling can be bypassed or is incorrectly scoped.

## INFERRED

Run controlled observations and estimate likely throttle scope.

The system must report confidence and limitations rather than presenting correlation as proof.

## CUSTOM

Allow user-provided scope-resolution logic.

Possible scope dimensions include:

* source IP;
* source subnet;
* route;
* proxy;
* region;
* credential;
* API key;
* account;
* tenant;
* user;
* session;
* cookie;
* authentication token;
* endpoint;
* operation;
* HTTP method;
* resource identifier;
* hostname;
* origin;
* combinations of dimensions.

The library must not automatically merge all route state when the user explicitly configures isolated scope testing.

The selected throttle-scope mode must be visible in logs and reports.

# 14. Custom definitions of success, failure, and throttling

Classification must be fully configurable.

Users must be able to define success using:

* HTTP status codes;
* status-code ranges;
* response headers;
* content type;
* JSON fields;
* structured response predicates;
* schema validation;
* bounded body matching;
* regular expressions;
* response latency;
* response size;
* custom synchronous callbacks;
* custom asynchronous callbacks;
* plugins.

Users must be able to define throttling using:

* HTTP 429;
* selected 403 responses;
* selected 503 responses;
* Retry-After;
* standard rate-limit headers;
* vendor-specific headers;
* JSON error codes;
* textual response markers;
* connection behavior;
* latency increases;
* repeated resets;
* challenge responses;
* custom callbacks;
* combinations of signals.

A throttle classification should include:

* whether throttling occurred;
* confidence;
* severity;
* likely scope;
* evidence;
* retry-after duration;
* reset time;
* whether concurrency should change;
* whether request rate should change;
* whether route allocation should change;
* whether a circuit should open;
* whether the event represents a security-testing finding.

Users must also be able to define:

* permanent errors;
* transient errors;
* retryable errors;
* ignored responses;
* acceptable partial responses;
* application-level successes;
* application-level failures.

Classification results must affect:

* optimization;
* retries;
* circuit breakers;
* route health;
* metrics;
* logs;
* reports;
* result sinks.

# 15. Request and workload input system

Provide robust, lazy, memory-bounded ways to define requests.

Support:

* one request;
* a list of requests;
* the same endpoint repeated N times;
* the same endpoint repeated until a stopping condition;
* the same endpoint with different query parameters;
* the same endpoint with different bodies;
* the same endpoint with generated headers;
* different endpoints;
* lazy iterables;
* asynchronous iterables;
* generators;
* callbacks;
* request factories;
* CSV input;
* JSON input;
* JSON Lines input;
* database streams;
* parameter matrices;
* Cartesian products;
* zipped parameter sets;
* request templates;
* weighted workload mixes;
* scenario phases;
* external producers;
* infinite sources with bounded execution limits.

A request definition should be able to include:

* logical request ID;
* method;
* URL;
* query parameters;
* repeated query parameters;
* headers;
* cookies;
* authentication;
* body;
* JSON;
* form data;
* multipart data;
* streaming content;
* timeout;
* absolute deadline;
* priority;
* workload class;
* tags;
* user metadata;
* request weight or cost;
* route restrictions;
* affinity key;
* credential scope;
* session scope;
* expected response properties;
* idempotency information;
* retry overrides;
* custom classifiers;
* response-retention policy.

Large or infinite request sources must be consumed lazily with backpressure.

Do not create a task for every planned request.

# 16. Open-loop and closed-loop workloads

Support both open-loop and closed-loop traffic models.

## Open-loop examples

* fixed requests per second;
* scheduled arrival times;
* burst patterns;
* step load;
* ramp load;
* spike load;
* production traffic replay;
* externally generated arrivals.

## Closed-loop examples

* maintain N active logical operations;
* issue the next request when one finishes;
* dynamically adjust N based on feedback;
* maintain a queue-depth objective;
* adapt concurrency while respecting a fixed rate.

Document coordinated omission and provide appropriate measurement or correction strategies for performance testing.

# 17. Scheduling and admission

Build a structured, memory-bounded execution pipeline.

Requirements include:

* bounded ingress queue;
* bounded ready queue;
* bounded result queue;
* backpressure;
* lazy request generation;
* priority scheduling;
* workload fairness;
* no starvation;
* graceful shutdown;
* safe cancellation;
* request deadlines;
* circuit-breaker admission;
* dynamic rate admission;
* dynamic concurrency admission;
* route assignment;
* connection-pool admission;
* per-origin isolation;
* per-route isolation;
* per-credential isolation;
* per-source-IP isolation;
* global safety ceilings.

Correctly separate:

* tasks;
* queued logical requests;
* admitted logical requests;
* active logical requests;
* request attempts;
* open connections;
* HTTP/2 streams;
* route capacity;
* target capacity;
* credential capacity;
* source-IP capacity;
* request-start rate.

Applicable admission constraints may include:

```
global capacity
target capacity
endpoint capacity
workload capacity
credential capacity
session capacity
route capacity
source-IP capacity
worker capacity
```

The system must acquire and release permits safely under success, failure, timeout, cancellation, and shutdown.

# 18. Retry and idempotency

Provide robust and configurable retry behavior.

Consider:

* HTTP method semantics;
* user-declared idempotency;
* idempotency keys;
* replayable versus non-replayable bodies;
* streaming bodies;
* logical-request deadlines;
* attempt deadlines;
* retry budgets;
* server-directed delays;
* exponential backoff;
* jitter;
* route-specific retries;
* same-route retries;
* alternate-route retries;
* credential-specific behavior;
* duplicate side effects;
* distributed execution;
* cancellation.

Safe defaults should avoid automatically retrying non-idempotent operations unless the user explicitly permits it or provides idempotency guarantees.

Authorized advanced users may configure unusual retry behavior, but it must be explicit and fully observable.

Always distinguish logical requests from attempts.

If one logical request succeeds after four failed attempts, report:

* one successful logical request;
* five total attempts;
* four retries.

# 19. Rate limiting and pacing

Rate limiting and concurrency control must remain separate concepts.

Support concepts such as:

* token bucket;
* leaky bucket;
* GCRA;
* fixed window;
* sliding window approximation;
* weighted request costs;
* per-key rate limits;
* hierarchical limits;
* local limiter state;
* optional distributed limiter state.

Understand and optionally parse:

* Retry-After;
* standard RateLimit headers;
* current relevant IETF RateLimit specifications or drafts;
* legacy X-RateLimit headers;
* vendor-specific rate headers;
* custom user-defined headers.

Handle:

* delta seconds;
* HTTP dates;
* epoch timestamps;
* malformed values;
* clock skew;
* multiple rate windows;
* weighted policies.

Users must be able to disable server-directed pacing or isolate it per route for authorized experiments, while ensuring the selected behavior is clearly logged and reported.

# 20. Route health and failure attribution

Maintain route-health state.

Possible signals include:

* connection success ratio;
* DNS success;
* TLS success;
* proxy authentication;
* latency distribution;
* successful goodput;
* throttle ratio;
* timeout ratio;
* consecutive failures;
* last success;
* last failure;
* active in-flight requests;
* circuit state;
* quarantine state;
* recovery-probe results.

Distinguish:

* origin failure;
* application failure;
* credential failure;
* proxy failure;
* local source-IP failure;
* network failure;
* TLS failure;
* target throttling;
* route-local throttling;
* shared throttling;
* ambiguous failure.

Do not automatically penalize the origin for a proxy authentication error.

Do not automatically penalize one route for a target-wide outage.

Where attribution is uncertain, preserve the uncertainty.

# 21. Circuit breakers and bulkheads

Support circuit breakers at relevant scopes such as:

* global;
* origin;
* target;
* endpoint;
* route;
* source IP;
* proxy;
* credential;
* session;
* workload class.

Support states conceptually equivalent to:

* CLOSED;
* OPEN;
* HALF_OPEN.

Consider:

* failure windows;
* minimum sample counts;
* error ratios;
* consecutive failures;
* reset delays;
* half-open probes;
* different treatment of throttle, overload, authentication errors, and transport errors.

Support bulkheads to prevent one target, route, workload, or credential from consuming all resources.

# 22. HTTP transport

Research and select a strong default transport.

HTTPX is a recommended starting candidate.

The transport layer should support or plan for:

* async HTTP;
* persistent clients;
* connection pooling;
* HTTP/1.1;
* HTTP/2;
* optional future HTTP/3 adapters;
* keep-alive;
* proxy support;
* source-address binding;
* custom DNS where practical;
* TLS verification;
* custom certificate authorities;
* mutual TLS;
* request streaming;
* response streaming;
* redirects;
* response-size limits;
* decompression limits;
* authentication plugins;
* custom transports;
* event hooks.

Do not create a new client or connection pool per request.

Do not treat connection count as equivalent to request concurrency, especially under HTTP/2.

Allow third-party transport adapters without changing the scheduler.

# 23. Observability

Observability is a primary product feature.

Provide:

* structured logs;
* standard logging compatibility;
* machine-readable event streams;
* metrics;
* traces;
* console progress;
* persistent run data;
* aggregate reports;
* sampled request details;
* controller history;
* route-allocation history;
* security-testing findings.

Recommended integrations include:

* Python logging;
* structlog;
* OpenTelemetry;
* Prometheus;
* JSON Lines;
* SQLite;
* optional Parquet;
* optional HTML reports.

Events should include concepts such as:

* run started;
* run stopped;
* request accepted;
* request rejected;
* request queued;
* request admitted;
* route selected;
* attempt started;
* attempt completed;
* retry scheduled;
* logical request succeeded;
* logical request failed;
* throttle detected;
* circuit changed;
* route quarantined;
* route recovered;
* adaptive decision made;
* constraint violation;
* checkpoint saved;
* sink failure.

Adaptive decisions must record:

* previous state;
* new state;
* input observations;
* confidence;
* objective;
* applicable constraints;
* reason;
* expected effect;
* observed effect.

Avoid high-cardinality metric labels.

Do not use raw request IDs, full URLs, arbitrary user tags, or unbounded error messages as Prometheus labels.

# 24. Logging and redaction

Logging should support:

* human-readable mode;
* structured JSON;
* configurable levels;
* success-event sampling;
* full retention of critical errors;
* full retention of adaptive decisions;
* full retention of constraint violations;
* configurable request and response metadata capture;
* correlation IDs;
* run IDs;
* logical request IDs;
* attempt IDs;
* route IDs;
* source-IP identifiers;
* credential scopes;
* trace IDs.

Do not log full request or response bodies by default.

Redact secrets before information reaches any log, trace, report, event, or result sink.

Redact at minimum:

* Authorization;
* Proxy-Authorization;
* Cookie;
* Set-Cookie;
* API keys;
* bearer tokens;
* refresh tokens;
* passwords;
* proxy credentials;
* configurable query parameters;
* configurable headers;
* configurable JSON fields.

# 25. Result model

Represent logical requests and attempts separately.

A logical request result should be able to contain:

* logical request ID;
* final classification;
* total duration;
* queue wait;
* limiter wait;
* connection-pool wait where measurable;
* attempts;
* retry count;
* final status;
* final route;
* routes attempted;
* source IPs attempted;
* error taxonomy;
* throttle evidence;
* controller state;
* request metadata;
* body-retention metadata;
* whether the request was cancelled;
* whether it expired;
* whether it was resumed;
* whether it was deduplicated;
* whether it was dead-lettered.

Do not retain full response bodies by default.

Support policies such as:

* no body;
* bounded prefix;
* bounded suffix;
* bounded full body;
* body hash;
* sampled body;
* streamed body;
* callback processing.

Always record truncation.

# 26. Reporting

Reports must distinguish:

* planned logical requests;
* generated logical requests;
* admitted logical requests;
* completed logical requests;
* successful logical requests;
* failed logical requests;
* throttled logical requests;
* attempts;
* retries;
* skipped requests;
* expired requests;
* cancelled requests;
* dead-lettered requests.

Include metrics such as:

* average goodput;
* peak goodput;
* time-window goodput;
* attempt rate;
* success ratio;
* failure ratio;
* throttle ratio;
* retry amplification;
* latency p50;
* latency p75;
* latency p90;
* latency p95;
* latency p99;
* latency p99.9 where meaningful;
* queue wait;
* limiter wait;
* connection-pool wait;
* status-code distribution;
* error taxonomy;
* target breakdown;
* endpoint breakdown;
* route breakdown;
* source-IP breakdown;
* credential breakdown;
* route-combination breakdown;
* route utilization;
* route efficiency;
* successful calls per route;
* successful calls per source IP;
* route-weight timeline;
* concurrency timeline;
* rate timeline;
* throttle timeline;
* circuit transitions;
* bytes transferred;
* estimated bandwidth;
* estimated cost;
* CPU and memory where available;
* stopping reason;
* unsatisfied constraints;
* incomplete-run warnings.

For authorized throttling tests, report findings such as:

* apparent throttle threshold;
* apparent burst capacity;
* apparent recovery time;
* likely throttle scope;
* whether limits appear shared across routes;
* whether limits appear shared across source IPs;
* whether limits appear shared across credentials;
* whether session changes affect throttling;
* whether endpoint changes affect throttling;
* whether parallel routes increase successful goodput;
* whether sequential route changes alter results;
* whether throttling appears bypassable within the tested scope;
* confidence;
* evidence;
* limitations;
* alternative explanations.

Do not present probabilistic inference as certain proof.

# 27. Streaming statistics

The library must support extremely large workloads without retaining every measurement.

Use or evaluate appropriate streaming techniques for:

* latency percentiles;
* throughput windows;
* error ratios;
* route comparisons;
* controller observations;
* memory usage.

Consider:

* HDR histograms;
* t-digest;
* bounded quantile sketches;
* rolling windows;
* exponentially weighted statistics.

Allow exact statistics only when explicitly selected for workloads small enough to fit safely in memory.

# 28. Result sinks and persistence

Support result sinks such as:

* bounded in-memory results;
* callbacks;
* JSON Lines;
* CSV;
* SQLite;
* optional Parquet;
* dead-letter files;
* multiple simultaneous sinks.

Sinks should support lifecycle management and explicit failure policies.

Possible sink failure policies:

* fail the run;
* retry the sink;
* disable the sink;
* log and continue;
* write a sink-failure event;
* send results to an alternate sink.

Use batching where appropriate.

Do not retain an entire run in memory before writing Parquet or SQLite.

# 29. Checkpointing and resume

Support interruption-safe operation.

Checkpointing should consider:

* source progress;
* completed logical request IDs;
* terminal results;
* idempotency keys;
* controller state;
* route state;
* configuration hash;
* schema version;
* run identity.

Resume must avoid accidentally re-executing terminal requests.

Document that network-side exactly-once behavior requires server-side idempotency or equivalent application guarantees.

# 30. Distributed execution

Design the single-process engine first, but support optional distributed mode.

Distributed execution may include:

* coordinator;
* workers;
* leases;
* heartbeats;
* work partitioning;
* work stealing;
* worker recovery;
* shared quotas;
* independent quotas;
* global rate limits;
* local route health;
* global route allocation;
* distributed retry budgets;
* result aggregation;
* configuration validation;
* graceful worker drain;
* checkpointing.

A shared quota must not accidentally be multiplied by the number of workers unless explicitly configured for an authorized experiment.

Distributed behavior should clearly state delivery guarantees.

Do not claim exactly-once network execution.

# 31. Plugin system

Use standard Python package entry points or another well-supported plugin mechanism.

Allow plugins for:

* transports;
* request sources;
* adaptive controllers;
* objective functions;
* success classifiers;
* throttle classifiers;
* error classifiers;
* route selectors;
* route-health policies;
* authentication;
* result sinks;
* metrics exporters;
* report generators;
* distributed coordinators;
* checkpoint stores.

Plugin loading should be:

* lazy;
* version-aware;
* failure-isolated;
* observable;
* optionally disabled in hardened environments.

# 32. Public API and developer experience

Design a small and intuitive common API while preserving deep extensibility.

Support:

* asynchronous usage;
* streaming results;
* lazy request sources;
* optional synchronous convenience wrappers;
* context-managed lifecycle;
* explicit configuration;
* typed models;
* custom policies;
* event subscriptions;
* result sinks;
* reports.

Do not expose every internal implementation detail through the primary API.

The project should include:

* full type hints;
* `py.typed`;
* clear exception hierarchy;
* examples;
* recipes;
* configuration reference;
* conceptual documentation;
* API documentation;
* plugin guide;
* migration policy;
* semantic versioning;
* changelog;
* contribution guide;
* security policy;
* code of conduct.

# 33. CLI

Provide an optional CLI suitable for large runs.

Possible commands should cover:

* configuration validation;
* execution;
* repeated endpoint execution;
* file-based workloads;
* scenario execution;
* report generation;
* run inspection;
* benchmark execution;
* plugin discovery;
* schema generation;
* version display.

The CLI should show useful live information such as:

* successful goodput;
* attempt rate;
* active logical requests;
* active attempts;
* current adaptive concurrency;
* per-route concurrency;
* queue depth;
* success count;
* failure count;
* throttle count;
* retry count;
* latency percentiles;
* route health;
* constraint warnings.

Support:

* graceful Ctrl+C;
* machine-readable output;
* no-color mode;
* no-ANSI mode;
* logging to files;
* configuration snapshots;
* emergency stop.

Avoid encouraging users to place secrets directly in shell command history.

# 34. Configuration sources

Support configuration through:

* Python objects;
* TOML;
* JSON;
* optional YAML;
* environment variables;
* CLI overrides.

Define deterministic precedence.

For example:

```
explicit Python or CLI override
> environment variable
> configuration file
> library default
```

Use typed validation.

Reject unknown fields by default, with an optional forward-compatibility mode.

Secret references must not be resolved into logs or serialized configuration reports.

# 35. Security and robustness

Use secure defaults:

* TLS verification enabled;
* no silent insecure fallback;
* bounded response sizes;
* decompression protection;
* redirect limits;
* redirect target validation;
* safe template expansion;
* no arbitrary `eval`;
* bounded regular-expression processing;
* secret redaction;
* safe report-file permissions;
* optional SSRF protection;
* hostname allowlists;
* CIDR allowlists;
* private-network policy;
* custom certificate support;
* mutual TLS;
* dependency scanning;
* security disclosure process.

# 36. Testing strategy

Use:

* pytest;
* AnyIO test support;
* RESPX or HTTPX mock transports;
* Hypothesis;
* deterministic fake clocks;
* local HTTP test servers;
* local proxy fixtures;
* reproducible network simulations.

Unit tests should cover:

* configuration authority;
* fixed values;
* bounded values;
* constraint precedence;
* conflict detection;
* rate-limit parsing;
* Retry-After parsing;
* success classification;
* throttle classification;
* retry classification;
* idempotency;
* controller state transitions;
* route selection;
* route health;
* circuit breakers;
* redaction;
* statistics;
* checkpointing;
* result accounting.

Property-based and stateful invariants should include:

* fixed values never change;
* bounded values never exceed bounds;
* disabled capabilities remain disabled;
* in-flight work never exceeds effective constraints;
* no leaked permits;
* no request starts after its deadline;
* non-idempotent operations are not retried without explicit permission;
* one logical request has one terminal state;
* attempts are counted separately from logical requests;
* queue sizes remain bounded;
* secrets never appear in serialized events;
* cancellation closes resources;
* route changes do not accidentally change fixed route counts;
* shared quota state remains shared when configured;
* isolated quota state remains isolated when configured;
* checkpoints do not repeat terminal request IDs;
* retry budgets are respected;
* no starvation under fair scheduling.

Integration tests should cover:

* HTTP/1.1;
* HTTP/2 where practical;
* direct routes;
* HTTP proxies;
* SOCKS proxies where practical;
* source-IP binding;
* TLS;
* custom CA;
* mutual TLS;
* route failures;
* proxy authentication failures;
* changing target capacity;
* throttling;
* Retry-After;
* malformed responses;
* connection resets;
* slow reads;
* slow writes;
* sink failures;
* graceful shutdown;
* resume;
* distributed coordination where implemented.

Do not perform uncontrolled load tests against public third-party services in CI.

# 37. Controller simulations

Create deterministic simulations for:

* fixed server concurrency capacity;
* fixed request-rate capacity;
* token-bucket rate limits;
* latency increasing with queue depth;
* sudden capacity reduction;
* sudden capacity increase;
* temporary outages;
* random errors;
* bursty errors;
* changing Retry-After values;
* one bad route;
* several unequal routes;
* routes sharing one quota;
* independent authorized quota scopes;
* source-IP-specific throttling;
* credential-specific throttling;
* session-specific throttling;
* ambiguous throttle behavior;
* distributed workers.

Measure controller behavior including:

* convergence time;
* overshoot;
* oscillation;
* recovery time;
* successful goodput;
* error rate;
* throttle rate;
* fairness;
* route allocation quality;
* stability under noisy observations.

# 38. Benchmarks

Create reproducible benchmarks comparing:

* sequential execution;
* fixed concurrency;
* fixed request rate;
* static multi-route balancing;
* adaptive concurrency;
* adaptive rate;
* adaptive route weighting;
* combined adaptive optimization.

Measure:

* successful goodput;
* attempt rate;
* success rate;
* failure rate;
* throttle rate;
* retry amplification;
* p50 latency;
* p95 latency;
* p99 latency;
* CPU;
* memory;
* event-loop lag;
* connection count;
* convergence time;
* overshoot;
* recovery;
* route fairness;
* route efficiency.

Every benchmark report must record:

* hardware;
* operating system;
* Python version;
* dependency versions;
* scenario parameters;
* configuration;
* controller;
* duration;
* random seed where applicable.

Do not publish unverifiable claims.

# 39. Documentation

Write documentation covering:

* quick start;
* common API usage;
* concurrency versus rate;
* logical requests versus attempts;
* adaptive optimization;
* fixed and adaptive configuration;
* optimizer authority;
* hard constraints versus preferences;
* route optimization;
* source-IP configuration;
* proxy configuration;
* route concurrency;
* route sequencing;
* throttle-scope modes;
* authorized throttle-bypass testing;
* custom classifiers;
* retries and idempotency;
* observability;
* metrics;
* tracing;
* persistence;
* reports;
* checkpointing;
* distributed execution;
* plugins;
* performance tuning;
* troubleshooting;
* legal and responsible use.

Examples should include:

* call one endpoint many times;
* call one endpoint with different parameters;
* call one endpoint with generated JSON bodies;
* call many endpoints;
* stream requests from a database;
* load requests from JSONL;
* fixed global concurrency;
* fixed concurrency per IP;
* fixed number of active routes;
* adaptive route weights;
* bounded adaptive concurrency;
* manual mode;
* assisted mode;
* adaptive mode;
* experimental mode;
* direct and proxy routes used concurrently;
* sequential route comparison;
* isolated throttle-scope testing;
* shared throttle-scope testing;
* custom success rules;
* custom throttle rules;
* Prometheus;
* OpenTelemetry;
* SQLite reports;
* Parquet output;
* interrupted-run recovery.

# 40. Project quality

Use:

* Python 3.11 or newer;
* a modern `pyproject.toml`;
* `src/` layout;
* Ruff;
* strict mypy or strict Pyright;
* pytest;
* Hypothesis;
* multi-platform GitHub Actions;
* wheel and source-distribution builds;
* installation testing from built artifacts;
* semantic versioning;
* conventional commit guidance;
* changelog;
* license;
* security policy;
* contribution guide;
* code of conduct;
* dependency-update automation.

Keep required dependencies minimal.

Use optional extras for substantial integrations such as:

* HTTP/2;
* SOCKS;
* Redis;
* OpenTelemetry;
* Prometheus;
* Parquet;
* CLI;
* distributed mode;
* development tools.

# 41. Architecture deliverables

Before implementation, produce:

1. a concise problem analysis;
2. competitor evaluation;
3. dependency evaluation;
4. recommended architecture;
5. major subsystem boundaries;
6. public API proposal;
7. configuration-authority model;
8. constraint-resolution model;
9. adaptive-controller strategy;
10. route-optimization strategy;
11. throttle-scope model;
12. observability strategy;
13. reporting strategy;
14. testing strategy;
15. security and misuse-risk analysis;
16. phased implementation plan;
17. architecture decision records.

Do not stop after planning.

Proceed to implementation incrementally.

Keep the repository runnable after every phase.

# 42. Suggested implementation phases

The exact phases may be adjusted after research.

A reasonable sequence is:

## Phase 1

* core models;
* configuration authority;
* fixed constraints;
* request sources;
* HTTP transport;
* bounded scheduler;
* fixed concurrency;
* basic result accounting;
* tests.

## Phase 2

* retry and idempotency;
* custom classifiers;
* rate limiting;
* Retry-After;
* circuit breakers;
* structured logs;
* persistent sinks.

## Phase 3

* adaptive concurrency;
* adaptive request rate;
* deterministic simulations;
* controller reporting;
* constraint-aware optimization.

## Phase 4

* multiple routes;
* proxies;
* source-IP binding;
* per-route concurrency;
* route health;
* adaptive route weighting;
* sequential and concurrent route strategies;
* throttle-scope modes.

## Phase 5

* advanced reporting;
* Prometheus;
* OpenTelemetry;
* Parquet;
* HTML reports;
* CLI;
* checkpointing;
* plugin system.

## Phase 6

* distributed execution;
* distributed rate limits;
* shared and isolated controller state;
* advanced benchmarks;
* release hardening.

# 43. Definition of done

The first stable release is not complete until it demonstrates:

* bounded memory under very large lazy workloads;
* bounded task creation;
* deterministic resource cleanup;
* correct cancellation;
* fixed values never being modified;
* bounded adaptive values staying within bounds;
* correct logical-request versus attempt accounting;
* custom success, error, and throttle definitions;
* fixed concurrency per IP;
* fixed route counts;
* adaptive behavior around fixed constants;
* simultaneous multi-route execution;
* sequential route experiments;
* adaptive route weighting;
* route quarantine and recovery;
* shared throttle scopes;
* isolated throttle scopes for authorized testing;
* reliable retry budgets;
* idempotency-aware retries;
* stable controller convergence;
* recovery after capacity changes;
* complete controller-decision reporting;
* persistent results;
* checkpoint and resume;
* secret-safe logs and traces;
* accurate large-scale latency statistics;
* reproducible benchmarks;
* complete documentation;
* clean package installation;
* supported-platform CI;
* wheel and source-distribution builds.

# 44. Final decision principles

When uncertain, prioritize:

* successful logical-request goodput over attempt volume;
* explicit optimizer authority;
* user-defined fixed constants;
* optimization around hard constraints;
* measured evidence over assumptions;
* explainable decisions;
* bounded operation;
* safe cancellation;
* accurate reporting;
* modular design;
* replaceable policies;
* robust route intelligence;
* strong observability;
* legitimate authorized security-testing support;
* excellent developer experience.

Do not silently weaken the system’s legitimate testing capabilities.

Do not silently override fixed user configuration.

Do not assume all throttling scopes are shared.

Do not assume all throttling scopes are independent.

Let the user declare scope, request inference, or deliberately isolate state for authorized testing.

The final library should maximize successful calls using every configuration dimension the user has explicitly authorized the optimizer to control, while treating every user-defined fixed value as an invariant.
