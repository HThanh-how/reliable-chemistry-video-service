# Architecture decision record

## Context and decision

The product needs asynchronous, visible, reliable video generation for exactly three known chemistry questions. We use a modular monolith: FastAPI, SQLite, an in-process bounded worker pool, deterministic reviewed lesson plans, offline speech, FFmpeg, and a filesystem artifact store.

This slice demonstrates the complete product boundary without paying for or depending on non-deterministic providers. Each replaceable part has a narrow interface. The architecture is intentionally not distributed until load or reliability requirements justify that complexity.

## Job state machine

| State | Meaning | Allowed next state |
|---|---|---|
| `queued` | Persisted and awaiting a worker | `processing` |
| `processing` | A generation attempt is running | `completed`, retry as `processing`, `failed` |
| `completed` | Valid audio/video artifact published | terminal |
| `failed` | Attempts exhausted; error is visible | terminal (resubmit creates a new job) |

Persistence occurs before worker notification. Workers poll and atomically claim durable queued rows in a SQLite `BEGIN IMMEDIATE` transaction, so notification loss cannot strand work and concurrent workers cannot claim the same row. SQLite runs in WAL mode with a busy timeout and an explicit schema version. On single-instance restart, interrupted `processing` jobs are requeued and only the persisted remaining attempt budget is used. An idempotency key has a unique database constraint and request fingerprint: matching retries return the original job while a mismatched payload returns `409`. Job and request identifiers are separate UUID v4 namespaces; OpenTelemetry propagates W3C trace context across service boundaries.

## Generation stages and guardrails

1. Resolve only a supported lesson; reject unknown inputs early. Persist classifier version, confidence, and reason for auditability.
2. Load a reviewed, versionable scene plan rather than asking an LLM at request time.
3. Render consistent 1280x720 frames with readable contrast and pacing.
4. Synthesize narration locally, one scene at a time.
5. Encode H.264/AAC MP4 with web fast-start.
6. Validate size, decodability, and presence of audio and video streams.
7. Atomically expose the path through completed job state and record a manifest.
8. Persist SHA-256 and byte size so downstream storage/CDN layers can verify integrity.

Failures retry with capped exponential backoff and jitter. Temporary work is cleaned even after exceptions. The error boundary prevents a corrupt or silent artifact from being marked complete.

## Production evolution

At higher load, place an API and worker deployment around Postgres + SQS/Temporal and object storage. Use transactional outbox enqueueing or broker-native deduplication, `SELECT ... FOR UPDATE SKIP LOCKED`/leases for claiming, heartbeat/timeout detection, a dead-letter queue, and signed artifact URLs. Keep the reviewed content as fallback when AI providers time out or fail schema/factual checks. Add provider budgets, circuit breakers, semantic and visual QA, trace propagation, and cost/quality telemetry per stage.

Concrete, non-default reference contracts and a Kubernetes deployment release gate live in
`enterprise-reference/`. Apply-ready manifests are intentionally deferred until the required
Postgres, broker, object-store, and split-process adapters exist.

## Security and privacy

The prototype supports an optional API key, input length/scope guardrails, safe filenames generated server-side, parameterized SQL, non-root Docker execution, and baseline browser security headers. Production requires managed identity, tenant authorization, rate limiting, encrypted storage, secret rotation, audit logs, retention policies, dependency/container scanning, and a restricted egress policy.
