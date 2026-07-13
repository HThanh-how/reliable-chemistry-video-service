# Changelog

## 1.1.0 - 2026-07-13

- Bound idempotency keys to request fingerprints and made concurrent creation race-safe.
- Hardened classifier intent matching, worker supervision, retry budgets and readiness checks.
- Continued server traces into background generation and moved blocking SQLite work off the event loop.
- Published artifacts atomically after validation and sanitized public failure details.
- Upgraded vulnerable dependencies, added dependency audit and container smoke gates, and clarified the Kubernetes release gate.

## 1.0.0 - 2026-07-10

- Added durable asynchronous chemistry video jobs with atomic claiming and restart recovery.
- Added deterministic narrated visual generation and three reviewed reference artifacts.
- Added versioned FastAPI endpoints, Scalar/Swagger explorers, OpenAPI auth and error contracts.
- Added idempotency, retries, validation, health checks, Prometheus metrics and JSON logs.
- Added Docker, CI, architecture/operations/submission documentation and full test coverage of critical boundaries.
- Added versioned classification evidence, persisted cross-process trace context, worker spans, and artifact SHA-256 integrity metadata.
