import pytest
from fastapi.testclient import TestClient

from chemistry_video import main
from chemistry_video.generator import DeterministicVideoGenerator
from chemistry_video.repository import SqliteJobRepository
from chemistry_video.service import JobProcessor


@pytest.fixture
def client(tmp_path, monkeypatch):
    repository = SqliteJobRepository(tmp_path / "test.db")
    generator = DeterministicVideoGenerator(tmp_path / "artifacts", "ffmpeg", "ffprobe")
    processor = JobProcessor(repository, generator, 1, 1)
    monkeypatch.setattr(main, "repository", repository)
    monkeypatch.setattr(main, "generator", generator)
    monkeypatch.setattr(main, "processor", processor)
    with TestClient(main.app) as test_client:
        yield test_client
