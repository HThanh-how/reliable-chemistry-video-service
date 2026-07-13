# Optional enterprise evolution blueprint

This directory is intentionally **not part of the default challenge runtime**. The submitted vertical slice uses SQLite, local artifacts, and a durable claim loop because that is the smallest reliable architecture for three reviewed queries. These assets demonstrate how the same boundaries evolve under real multi-tenant load without pretending the challenge needs that infrastructure.

## Target topology

```text
Clients -> API replicas -> PostgreSQL
             |               |
             |          transactional outbox
             |               v
             +----------> broker topic -> worker replicas -> object storage/CDN
                                |                 |
                                +---- DLQ         +---- provider APIs

All components -> OpenTelemetry Collector -> traces/metrics/log backend
```

Mapping from prototype to production:

| Current boundary | Production adapter | Why/when |
|---|---|---|
| `SqliteJobRepository` | PostgreSQL repository | multiple replicas, row locking, reporting |
| SQLite durable polling | transactional outbox + Kafka/SQS | reliable delivery and backpressure |
| `JobProcessor` | stateless worker deployment | independent autoscaling and failure isolation |
| local artifact path | S3-compatible object store | durable storage, lifecycle and signed delivery |
| in-process metrics | OTel Collector + Prometheus | centralized telemetry and alerting |

Included reference assets:

- `postgres/schema.sql`: job, outbox, attempt and artifact tables with constraints/indexes.
- `contracts/video-jobs.asyncapi.yaml`: versioned worker event contract.
- `kubernetes/README.md`: an explicit production deployment release gate. Apply-ready
  manifests are intentionally withheld until the Postgres, broker, object-store, and split
  API/worker adapters exist.
- `observability/otel-collector.yaml`: OTLP ingest and trace/metrics pipelines.

These are reviewable blueprints rather than a second half-integrated runtime. Before production
use, implement the documented adapters, provision managed PostgreSQL, broker, object storage,
identity/secrets and ingress/TLS, then produce and validate deployment manifests through the
deployment platform.
