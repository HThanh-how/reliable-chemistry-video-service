# Kubernetes deployment design gate

This directory intentionally contains no apply-ready manifests. The challenge runtime is a
single-process SQLite/filesystem deployment; presenting it as a horizontally scalable
Kubernetes workload would be misleading and unsafe.

Create Helm/Kustomize manifests only after the production adapters described in the parent
directory exist. The deployment release gate is:

1. Add separate API-only and worker entrypoints. API pods must never start embedded workers.
2. Replace SQLite with the PostgreSQL repository and transactional-outbox publisher.
3. Replace local artifact paths with object storage and signed delivery URLs.
4. Consume the versioned AsyncAPI job event with lease/heartbeat and idempotent completion.
5. Build immutable images, pin them by digest, and publish an SBOM and provenance attestation.
6. Run as non-root with a read-only root filesystem and explicit writable `/tmp` only.
7. Configure startup, readiness, and liveness probes for each independently deployable role.
8. Define requests/limits, topology spread, PodDisruptionBudgets, and worker autoscaling from
   broker queue depth.
9. Start from default-deny ingress and egress. Add explicit DNS, PostgreSQL, broker, object
   storage, and OTLP egress destinations; allow API ingress only from the ingress controller.
10. Source credentials from the platform secret manager and enforce workload identity, TLS,
    rotation, and per-tenant authorization.

Required release validation includes schema migration tests, broker redelivery/DLQ tests,
rolling-deployment and termination tests, network-policy tests, image scanning, policy-as-code,
and an end-to-end canary that creates and downloads a validated MP4.

Keeping this as a design gate prevents reviewers or operators from accidentally applying
placeholder manifests that reference adapters and entrypoints the prototype does not ship.
