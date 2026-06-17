# Security Policy

## Reporting a vulnerability

Please report security vulnerabilities privately to the maintainers (open a
GitHub security advisory or email the address in `pyproject.toml`). Do not file
public issues for undisclosed vulnerabilities. We aim to acknowledge within a few
business days.

## Responsible & authorized use

`goodput` can generate very high request volumes and supports **authorized**
testing of throttling and anti-abuse systems, including whether throttling is
correctly scoped or can be bypassed across routes, source IPs, sessions,
credentials, or tenants.

**This library does not grant permission to test any system.**

- You must obtain authorization from the target owner before testing.
- You are responsible for legal, contractual, ethical, and regulatory compliance.
- Unauthorized use may be illegal.
- For production testing, use explicit scope, ceilings (`SafetyCeilings`),
  monitoring, and emergency-stop procedures.
- The developer/operator using the library is responsible for its use.

See [`docs/legal.md`](docs/legal.md) for the full position.

## Out of scope by design

`goodput` deliberately excludes offensive capabilities unrelated to throughput
and throttle validation. It does **not** include, and we will **not** accept
contributions for:

- credential theft;
- exploit delivery or vulnerability exploitation;
- CAPTCHA bypass;
- stealth, concealment, or detection evasion;
- target discovery / scanning;
- malicious payload generation.

## Secure defaults

- TLS verification is enabled; there is no silent insecure fallback.
- Response sizes are bounded; redirects are limited.
- Secrets (Authorization, Proxy-Authorization, Cookies, API keys, tokens,
  proxy credentials, and configurable fields) are redacted before reaching any
  log, trace, report, event, or result sink.
- No networking and no logging configuration happen at import time.
