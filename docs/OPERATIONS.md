# Operations runbook

## Signals

- Liveness: `GET /health/live` proves the process event loop can respond.
- Readiness: `GET /health/ready` verifies persistence access and reports queue depth.
- Metrics: `GET /metrics` reports SQL-aggregated job counts, queue depth, retries, outcomes, and generation time in Prometheus text format.
- Logs/traces: JSON to stdout with request, job, `trace_id`, and `span_id`. The API accepts W3C `traceparent`, returns `X-Trace-ID`, and optionally exports spans to an OTLP HTTP collector via `OTEL_EXPORTER_OTLP_ENDPOINT`.

Alert on sustained queue growth, any spike in `failed`, repeated generation retry warnings, disk pressure in the artifact volume, and readiness failures. A completed database row whose file is missing returns `ARTIFACT_MISSING` and should page the storage owner.

## Recovery

Restarting a single instance recovers queued and interrupted work from SQLite. Do not run multiple
replicas against the same SQLite file. Back up the database and artifact volume together; sidecar
manifests make artifacts auditable. Readiness checks database writability, artifact-volume
writability, worker liveness, FFmpeg/ffprobe, and the platform speech executable. If readiness
fails, inspect the structured internal exception log, verify container packages and volumes, and
run a canary request after remediation.
