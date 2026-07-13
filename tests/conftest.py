import pytest
from fastapi.testclient import TestClient

from chemistry_video import main
from chemistry_video.repository import SqliteJobRepository


class NoopProcessor:
    """Keep API contract tests deterministic; worker behavior is tested separately."""

    completed_total = 0
    failed_total = 0
    retry_total = 0
    generation_seconds_total = 0.0
    is_healthy = True

    async def start(self):
        return None

    async def stop(self):
        return None

    async def enqueue(self, _job_id):
        return None


@pytest.fixture
def client(tmp_path, monkeypatch):
    repository = SqliteJobRepository(tmp_path / "test.db")
    processor = NoopProcessor()
    monkeypatch.setattr(main, "repository", repository)
    monkeypatch.setattr(main, "processor", processor)
    with TestClient(main.app) as test_client:
        yield test_client
