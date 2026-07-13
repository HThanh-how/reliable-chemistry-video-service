import asyncio
import json
import logging
import os
import shutil
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response, Security, status
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import APIKeyHeader
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .classifier import RuleBasedChemistryClassifier
from .config import get_settings
from .domain import (
    ApiError,
    ArtifactInfo,
    ClassificationInfo,
    ErrorDetail,
    Job,
    JobList,
    JobStatus,
    VideoJobResponse,
    VideoRequest,
)
from .generator import DeterministicVideoGenerator
from .repository import IdempotencyConflictError, SqliteJobRepository
from .service import JobProcessor, new_job_id, new_request_id
from .telemetry import (
    TraceContextFilter,
    configure_telemetry,
    current_trace_id,
    current_traceparent,
    shutdown_telemetry,
)

settings = get_settings()
repository = SqliteJobRepository(settings.database_path)
generator = DeterministicVideoGenerator(
    settings.artifact_dir, settings.ffmpeg_binary, settings.ffprobe_binary
)
processor = JobProcessor(
    repository, generator, settings.max_concurrent_jobs, settings.max_generation_attempts
)
classifier = RuleBasedChemistryClassifier()
started_at = time.monotonic()
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
ERROR_RESPONSES = {
    401: {"model": ApiError, "description": "Authentication failed"},
    404: {"model": ApiError, "description": "Job not found"},
    409: {"model": ApiError, "description": "Artifact is not ready"},
    422: {"model": ApiError, "description": "Invalid or unsupported request"},
    500: {"model": ApiError, "description": "Artifact or generation failure"},
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for key in (
            "request_id",
            "job_id",
            "topic",
            "attempt",
            "error",
            "method",
            "path",
            "status",
            "duration_ms",
            "trace_id",
            "span_id",
        ):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
handler.addFilter(TraceContextFilter())
logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    repository.initialize()
    settings.artifact_dir.mkdir(parents=True, exist_ok=True)
    await processor.start()
    try:
        yield
    finally:
        await processor.stop()
        shutdown_telemetry(telemetry_provider)


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description="Asynchronous, reliable, cost-conscious educational video generation.",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_tags=[
        {"name": "videos", "description": "Submit and inspect video jobs"},
        {"name": "operations", "description": "Service health and observability"},
    ],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", new_request_id())[:80]
    request.state.request_id = request_id
    begin = time.monotonic()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    trace_id = current_trace_id()
    if trace_id:
        response.headers["X-Trace-ID"] = trace_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    operational_path = request.url.path.startswith("/health/") or request.url.path == "/metrics"
    response.headers["Cache-Control"] = (
        "no-store"
        if request.url.path.startswith("/api/") or operational_path
        else "public, max-age=3600"
    )
    logging.getLogger("api").info(
        "request",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": round((time.monotonic() - begin) * 1000, 2),
        },
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed",
                "details": exc.errors(),
            }
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    content = {
        "error": {
            "code": detail.get("code", f"HTTP_{exc.status_code}"),
            "message": detail.get("message", "Request failed"),
        }
    }
    return JSONResponse(status_code=exc.status_code, content=content, headers=exc.headers)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    logging.getLogger("api").exception(
        "unhandled_error",
        extra={"request_id": getattr(request.state, "request_id", None), "error": str(exc)},
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected server error occurred",
            }
        },
    )


def require_api_key(x_api_key: str | None = Security(api_key_header)) -> None:
    if settings.api_key and x_api_key != settings.api_key:
        raise HTTPException(
            status_code=401,
            detail={"code": "UNAUTHORIZED", "message": "A valid X-API-Key is required"},
        )


def serialize(job: Job) -> VideoJobResponse:
    return VideoJobResponse(
        id=job.id,
        query=job.query,
        topic=job.topic,
        status=job.status,
        progress=job.progress,
        attempts=job.attempts,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
        artifact_url=f"/api/v1/videos/{job.id}/artifact"
        if job.status == JobStatus.COMPLETED
        else None,
        classification=ClassificationInfo(
            version=job.classifier_version,
            confidence=job.classification_confidence,
            reason=job.classification_reason,
        ),
        artifact=ArtifactInfo(
            url=f"/api/v1/videos/{job.id}/artifact",
            sha256=job.artifact_sha256,
            size_bytes=job.artifact_size_bytes,
        )
        if job.status == JobStatus.COMPLETED
        else None,
        error=ErrorDetail(code=job.error_code, message=job.error_message)
        if job.error_code and job.error_message
        else None,
    )


@app.post(
    "/api/v1/videos",
    response_model=VideoJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["videos"],
    dependencies=[Security(require_api_key)],
    responses={
        **ERROR_RESPONSES,
        400: {"model": ApiError, "description": "Invalid Idempotency-Key header"},
        202: {
            "description": "Job durably accepted",
            "headers": {
                "Location": {"description": "Job resource URL", "schema": {"type": "string"}},
                "Retry-After": {
                    "description": "Suggested polling delay",
                    "schema": {"type": "integer"},
                },
            },
        },
    },
)
async def create_video(
    payload: VideoRequest,
    response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    traceparent: str | None = Header(None, alias="traceparent"),
):
    classification = classifier.classify(payload.query)
    if not classification:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNSUPPORTED_TOPIC",
                "message": "Supported queries: pH scale, covalent bond formation, and ionic versus covalent bonding.",
            },
        )
    if idempotency_key and len(idempotency_key) > 128:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_IDEMPOTENCY_KEY",
                "message": "Idempotency-Key must be at most 128 characters",
            },
        )
    if idempotency_key is not None and not idempotency_key.strip():
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_IDEMPOTENCY_KEY",
                "message": "Idempotency-Key must not be empty",
            },
        )
    try:
        job, created = await asyncio.to_thread(
            repository.create,
            new_job_id(),
            payload.query.strip(),
            classification.lesson.slug,
            idempotency_key,
            classifier_version=classification.classifier_version,
            classification_confidence=classification.confidence,
            classification_reason=classification.reason,
            traceparent=current_traceparent() or traceparent,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "IDEMPOTENCY_KEY_REUSED",
                "message": "Idempotency-Key is already associated with a different request",
            },
        ) from exc
    response.headers["Location"] = f"/api/v1/videos/{job.id}"
    response.headers["Retry-After"] = "3"
    if created:
        await processor.enqueue(job.id)
    return serialize(job)


@app.get(
    "/api/v1/videos",
    response_model=JobList,
    tags=["videos"],
    dependencies=[Security(require_api_key)],
    responses={401: ERROR_RESPONSES[401]},
)
def list_videos(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    job_status: JobStatus | None = Query(None, alias="status"),
):
    jobs, total = repository.list(limit, offset, job_status)
    return JobList(items=[serialize(job) for job in jobs], total=total, limit=limit, offset=offset)


@app.get(
    "/api/v1/videos/{job_id}",
    response_model=VideoJobResponse,
    tags=["videos"],
    dependencies=[Security(require_api_key)],
    responses={401: ERROR_RESPONSES[401], 404: ERROR_RESPONSES[404]},
)
def get_video(job_id: str):
    job = repository.get(job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "JOB_NOT_FOUND", "message": "Video job was not found"}
        )
    return serialize(job)


@app.get(
    "/api/v1/videos/{job_id}/artifact",
    tags=["videos"],
    response_class=FileResponse,
    responses={
        200: {"description": "Generated MP4", "content": {"video/mp4": {}}},
        **ERROR_RESPONSES,
    },
    dependencies=[Security(require_api_key)],
)
def get_artifact(job_id: str):
    job = repository.get(job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "JOB_NOT_FOUND", "message": "Video job was not found"}
        )
    if job.status != JobStatus.COMPLETED or not job.artifact_path:
        raise HTTPException(
            status_code=409,
            detail={"code": "ARTIFACT_NOT_READY", "message": f"Job status is {job.status}"},
        )
    path = Path(job.artifact_path)
    if not path.is_file():
        raise HTTPException(
            status_code=500,
            detail={
                "code": "ARTIFACT_MISSING",
                "message": "Artifact metadata exists but the file is unavailable",
            },
        )
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"{job.topic}.mp4",
        headers={"Accept-Ranges": "bytes"},
    )


@app.get("/health/live", tags=["operations"])
def live():
    return {"status": "ok", "uptime_seconds": round(time.monotonic() - started_at, 1)}


@app.get("/health/ready", tags=["operations"])
def ready():
    try:
        repository.check_writable()
        missing = [
            binary
            for binary in (
                settings.ffmpeg_binary,
                settings.ffprobe_binary,
                "powershell" if os.name == "nt" else "espeak-ng",
            )
            if not shutil.which(binary)
        ]
        if missing:
            raise RuntimeError(f"Missing media binaries: {', '.join(missing)}")
        if not processor.is_healthy:
            raise RuntimeError("Background worker pool is not healthy")
        with tempfile.NamedTemporaryFile(dir=settings.artifact_dir, prefix=".ready-") as probe:
            probe.write(b"ok")
            probe.flush()
        return {"status": "ready", "queue_depth": repository.queue_depth()}
    except Exception as exc:
        logging.getLogger("api").exception("readiness_check_failed", extra={"error": str(exc)})
        raise HTTPException(
            status_code=503,
            detail={
                "code": "NOT_READY",
                "message": "One or more service dependencies are unavailable",
            },
        ) from exc


@app.get("/metrics", tags=["operations"], include_in_schema=False)
def metrics():
    counts = repository.count_by_status()
    total = sum(counts.values())
    lines = [
        "# HELP chemistry_video_jobs_total Number of jobs by status",
        "# TYPE chemistry_video_jobs_total gauge",
    ]
    lines.extend(
        f'chemistry_video_jobs_total{{status="{key.value}"}} {value}'
        for key, value in counts.items()
    )
    lines += [
        "# HELP chemistry_video_jobs_database_total Total jobs in persistence",
        "# TYPE chemistry_video_jobs_database_total gauge",
        f"chemistry_video_jobs_database_total {total}",
        f"chemistry_video_queue_depth {repository.queue_depth()}",
        "# TYPE chemistry_video_generation_completed_total counter",
        f"chemistry_video_generation_completed_total {processor.completed_total}",
        "# TYPE chemistry_video_generation_failed_total counter",
        f"chemistry_video_generation_failed_total {processor.failed_total}",
        "# TYPE chemistry_video_generation_retries_total counter",
        f"chemistry_video_generation_retries_total {processor.retry_total}",
        "# TYPE chemistry_video_generation_seconds_total counter",
        f"chemistry_video_generation_seconds_total {processor.generation_seconds_total:.3f}",
    ]
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@app.get("/docs", response_class=HTMLResponse, include_in_schema=False)
def scalar_docs():
    return """<!doctype html><html><head><title>Chemistry Video API</title><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'></head><body><script id='api-reference' data-url='/openapi.json'></script><script src='https://cdn.jsdelivr.net/npm/@scalar/api-reference@1.62.5'></script></body></html>"""


@app.get("/swagger", include_in_schema=False)
def swagger_fallback():
    return get_swagger_ui_html(openapi_url=app.openapi_url, title=f"{settings.app_name} - Swagger")


@app.get("/", include_in_schema=False)
def root():
    return {
        "service": settings.app_name,
        "version": __version__,
        "docs": "/docs",
        "health": "/health/ready",
    }


# Instrument only after application middleware/routes exist so the active span
# surrounds request logging and response correlation headers.
telemetry_provider = configure_telemetry(app, settings)
