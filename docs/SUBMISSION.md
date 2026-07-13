# Submission checklist and walkthrough

## Repository checklist

- [x] FastAPI backend, versioned API, Scalar and OpenAPI
- [x] Durable asynchronous lifecycle and visible status
- [x] List/get/artifact endpoints
- [x] Three committed narrated MP4 artifacts and exact input manifest
- [x] Retry, recovery, idempotency, validation, structured failures
- [x] Tests, lint, CI, Docker, architecture and operations notes
- [x] Cost and production evolution documented
- [x] Push to `https://github.com/HThanh-how/reliable-chemistry-video-service`
- [ ] Grant read access to `praveen.k@growtrics.ai` and `tech@growtrics.ai`
- [ ] Upload the screen-and-face recording and paste its Google Drive link

## Suggested 5-minute API walkthrough

1. Show the repository root and explain the reviewed-storyboard decision: predictable quality and zero provider cost for the three-question scope.
2. Run `pytest` and point out the real FFmpeg/TTS integration test plus concurrency, retry, recovery, auth, and OpenAPI tests.
3. Start with `uvicorn chemistry_video.main:app --reload`, open `/docs`, and show the API-key scheme and error responses.
4. Submit all three questions using `python scripts/demo.py`; point out `202`, `Location`, `Retry-After`, `queued/processing/completed`, and idempotency.
5. Open each committed MP4 in `artifacts/reference`, highlighting the topic-specific diagram and narration.
6. Show `/metrics`, `/health/ready`, JSON logs, and sidecar cost manifests.
7. Close with the production evolution: Postgres + transactional outbox/broker, managed workers, object storage, signed URLs, OpenTelemetry, and provider quality/cost guardrails.

Record the full screen and face from the beginning of this walkthrough. Verify the Drive link in an incognito window before submitting.
