from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class JobStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class VideoRequest(BaseModel):
    query: str = Field(min_length=5, max_length=200, examples=["How does the pH scale work?"])


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]] | None = None


class ApiError(BaseModel):
    error: ErrorDetail


class ClassificationInfo(BaseModel):
    version: str
    confidence: float = Field(ge=0, le=1)
    reason: str


class ArtifactInfo(BaseModel):
    url: str
    sha256: str | None = None
    size_bytes: int | None = None


class VideoJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    query: str
    topic: str
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    attempts: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    artifact_url: str | None = None
    classification: ClassificationInfo
    artifact: ArtifactInfo | None = None
    error: ErrorDetail | None = None


class JobList(BaseModel):
    items: list[VideoJobResponse]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class Job:
    id: str
    query: str
    topic: str
    status: JobStatus
    progress: int
    attempts: int
    artifact_path: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    classifier_version: str
    classification_confidence: float
    classification_reason: str
    traceparent: str | None
    artifact_sha256: str | None
    artifact_size_bytes: int | None


def now_utc() -> datetime:
    return datetime.now(UTC)
