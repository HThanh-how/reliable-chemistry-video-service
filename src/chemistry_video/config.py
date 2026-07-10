from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Chemistry Video Service"
    app_env: str = "development"
    database_path: Path = Path("data/jobs.db")
    artifact_dir: Path = Path("artifacts")
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    max_concurrent_jobs: int = Field(2, ge=1, le=8)
    max_generation_attempts: int = Field(3, ge=1, le=5)
    api_key: str | None = None
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "chemistry-video-service"
    max_query_length: int = Field(200, ge=20, le=1000)


@lru_cache
def get_settings() -> Settings:
    return Settings()
