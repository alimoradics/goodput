# Legal & responsible use

`goodput` is a high-volume HTTP execution and load-generation framework that also
supports **authorized** security testing of throttling and anti-abuse systems.

## The library does not grant permission to test any system

Running `goodput` against a target does **not** make that test authorized. You —
the operator — are solely responsible for ensuring you have permission.

Before testing any system you do not own:

1. Obtain **written authorization** from the target owner that explicitly covers
   load/stress/throttle testing and any multi-route, multi-IP, multi-credential,
   or multi-tenant techniques you intend to use.
2. Define an explicit **scope** (hosts, endpoints, time windows, volume ceilings).
3. Configure **ceilings** via `SafetyCeilings` (`max_logical_requests`,
   `max_runtime_seconds`, `max_attempts`, bandwidth limits where measurable).
4. Set up **monitoring** and an **emergency-stop** procedure (`Engine.emergency_stop()`).
5. Record **immutable run metadata** (`AuthorizationContext`: authorization
   reference, engagement/ticket id, operator identity) for auditability.

## Your responsibilities

- Legal, contractual, ethical, and regulatory compliance.
- Not exceeding the authorized scope.
- Ensuring tests do not harm third parties or shared infrastructure.

**Unauthorized use may be illegal.** The developer or operator using the library
is responsible for its use.

## Why the authorization features exist

The authorization scaffolding (host/CIDR allowlists, deny lists, ceilings,
emergency stop, immutable metadata) exists to **improve auditability and reduce
accidental misuse** — not to verify that you are authorized. They do not, and
cannot, confirm authorization on your behalf.

## What is intentionally excluded

`goodput` does not include credential theft, exploit delivery, CAPTCHA bypass,
stealth/evasion, target discovery, or malicious payload generation. These are out
of scope and will not be added.
