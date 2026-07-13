# Chemistry Video Service

A production-shaped FastAPI prototype that turns one of three supported chemistry questions into a short narrated MP4. The API returns immediately with a durable job, renders asynchronously, exposes explicit state, and serves the finished artifact. Generation is deterministic, offline, and costs $0 per run.

## Quick start

Prerequisites: Python 3.11+, FFmpeg/ffprobe, and a speech engine (`System.Speech` on Windows or `espeak-ng` on Linux).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
uvicorn chemistry_video.main:app --reload
```

Open **http://localhost:8000/docs** for the Scalar API explorer. OpenAPI JSON is at `/openapi.json`; `/swagger` is a fallback explorer.

Docker is the most reproducible option:

```bash
docker compose up --build
```

## API walkthrough

```bash
# Submit (202 + Location and Retry-After headers)
curl -i -X POST http://localhost:8000/api/v1/videos \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: learner-42-ph" \
  -d '{"query":"How does the pH scale work?"}'

# Poll, list, and download
curl http://localhost:8000/api/v1/videos/vid_REPLACE_ME
curl "http://localhost:8000/api/v1/videos?status=completed"
curl -OJ http://localhost:8000/api/v1/videos/vid_REPLACE_ME/artifact
```

Run `python scripts/demo.py` with the server running to submit all three required questions. The committed reference outputs and exact inputs are in [`artifacts/reference`](artifacts/reference).

Supported scope:

- `How does the pH scale work?`
- `Why do atoms form covalent bonds?`
- `What is the difference between ionic and covalent bonding?`

Nearby wording is accepted by a deliberately small resolver. Other topics return a structured `422 UNSUPPORTED_TOPIC` rather than silently generating weak content.

Every accepted job exposes an auditable classification block with classifier version, confidence, and reason. Exact canonical queries score `1.0`; reviewed token-and-intent rule matches score `0.95`. The `TopicClassifier` protocol is the extension point for an embedding or LLM classifier without coupling routing to provider code.

## Test and quality checks

```bash
pytest
ruff check .
```

The API also exposes `/health/live`, `/health/ready`, and Prometheus-format `/metrics`. Readiness verifies writable persistence and artifact storage, live workers, and the FFmpeg/TTS toolchain; operational responses are never cacheable. Set `API_KEY` to require the OpenAPI-documented `X-API-Key` on video endpoints. Jobs use collision-resistant UUID v4 identifiers (`vid_...`); requests use separate `req_...` correlation IDs. OpenTelemetry accepts W3C `traceparent`, emits `X-Trace-ID`, enriches JSON logs with `trace_id`/`span_id`, and exports spans over OTLP HTTP when `OTEL_EXPORTER_OTLP_ENDPOINT` is configured with either a collector base URL or a full `/v1/traces` URL.

## Architecture

```text
HTTP / OpenAPI
      |
      v
 FastAPI routes -----> SQLite job repository
      |                       ^
      v                       |
 durable DB claims -> job processor (retry/backoff)
                              |
                              v
                   VideoGenerator interface
                     |       |       |
                  curated   offline  FFmpeg + validation
                  lessons   TTS      MP4 + JSON manifest
                                      |
                                      v
                              local artifact store
```

Lifecycle: `queued -> processing -> completed | failed`. Submission is idempotent when the client provides `Idempotency-Key`; the key is bound to a request fingerprint, and reuse for a different request returns `409 IDEMPOTENCY_KEY_REUSED`. SQLite makes state survive restarts; startup requeues interrupted jobs. Workers claim queued rows inside an immediate transaction, closing the persist-before-enqueue loss window and preventing duplicate claims. The worker pool has bounded concurrency and performs up to three persisted attempts with exponential backoff and jitter. A completed artifact is published only after ffprobe confirms both video and audio streams.

Boundaries are intentionally explicit:

- `repository.py`: WAL-mode persistence, schema versioning, atomic claims, and job state. Swap for Postgres without changing routes or generation.
- `classifier.py`: versioned intent classification with confidence/reason and a provider protocol.
- `generator.py`: rendering/TTS/validation. A real implementation can inject LLM storyboard, cloud TTS, or generative media providers behind the same contract.
- `content.py`: reviewed lesson/storyboard catalog. This is the reliability fallback and current source of truth.
- `service.py`: queue, retries, recovery, and orchestration. In production this moves to SQS/Celery/Temporal while preserving state transitions.
- artifact files plus sidecar manifests: storage boundary. Production would use object storage and signed URLs.

### Reliability and product choices

The required scope is only three concepts, so reviewed storyboards beat an LLM call on cost, latency, factual consistency, and repeatability. Narration and visuals are generated locally; no secrets, network, or lucky prompt is required. Queries are classified only into known lessons, every artifact is validated, failures retain a safe public error code plus useful diagnostic message, interrupted work recovers, and duplicate submissions can be collapsed.

The durable SQLite claim loop is safe for modest local concurrency, but SQLite remains the scaling limit. High-volume production should use Postgres plus SQS/Temporal, S3, signed artifact URLs, OpenTelemetry traces, per-tenant rate limits, cancellation, dead-letter queues, and malware/content scanning.

### Cost and quality

Current marginal provider cost: **$0.00/video**; compute is typically tens of seconds of local CPU. A production hybrid could keep the reviewed storyboard ($0), use neural TTS (roughly fractions of a cent for this script), and reserve image/video generation for only the scenes that benefit. The JSON sidecar records generator version, input, topic, scene count, and estimated cost for auditability. Completed job metadata also records SHA-256 and byte size for artifact integrity verification.

## Project layout

```text
src/chemistry_video/  API, domain, repository, worker, generator
tests/                API, auth, recovery, concurrency, retry, and real-media tests
scripts/demo.py       three-query API walkthrough
artifacts/reference/  committed best outputs + input manifest
docs/                 decisions and operations notes
.github/workflows/    CI lint/test gate
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for tradeoffs, scaling path, and failure handling, and [`docs/OPERATIONS.md`](docs/OPERATIONS.md) for runbook guidance.

## Optional enterprise blueprint

[`enterprise-reference`](enterprise-reference) contains a deliberately non-default production evolution pack: normalized PostgreSQL/outbox schema, an AsyncAPI broker contract, a Kubernetes deployment design gate, and an OpenTelemetry Collector pipeline. It is kept outside the runnable challenge slice so reviewers can inspect the scaling design without mistaking placeholder infrastructure for a deployable production stack.
