import pytest

from chemistry_video.domain import JobStatus
from chemistry_video.repository import SqliteJobRepository
from chemistry_video.service import JobProcessor


class FlakyGenerator:
    def __init__(self, output):
        self.calls = 0
        self.output = output

    def generate(self, *_):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("temporary provider failure")
        self.output.write_bytes(b"valid artifact placeholder")
        return self.output


class FailingGenerator:
    def generate(self, *_):
        raise RuntimeError("private filesystem path: C:/secrets/provider-key")


@pytest.mark.asyncio
async def test_generation_retries_then_completes(tmp_path, monkeypatch):
    repository = SqliteJobRepository(tmp_path / "jobs.db")
    repository.initialize()
    repository.create("job-1", "query", "ph-scale", None)
    generator = FlakyGenerator(tmp_path / "video.mp4")
    processor = JobProcessor(repository, generator, 1, 2)

    async def no_delay(_):
        return None

    monkeypatch.setattr("chemistry_video.service.asyncio.sleep", no_delay)
    await processor._process("job-1")

    job = repository.get("job-1")
    assert job.status == JobStatus.COMPLETED
    assert job.attempts == 2
    assert processor.retry_total == 1
    assert generator.calls == 2
    assert job.artifact_sha256 is not None
    assert job.artifact_size_bytes == len(b"valid artifact placeholder")


@pytest.mark.asyncio
async def test_generation_failure_exposes_only_sanitized_public_error(tmp_path):
    repository = SqliteJobRepository(tmp_path / "jobs.db")
    repository.initialize()
    repository.create("job-1", "query", "ph-scale", None)
    processor = JobProcessor(repository, FailingGenerator(), 1, 1)

    await processor._process("job-1")

    job = repository.get("job-1")
    assert job.status == JobStatus.FAILED
    assert job.error_code == "GENERATION_FAILED"
    assert job.error_message == "Video generation failed after all retry attempts"
    assert "provider-key" not in job.error_message
