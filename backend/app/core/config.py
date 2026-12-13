from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # Audio pipeline
    audio_pipeline_mode: Literal["real", "mock"] = Field(default="real")
    device: Literal["cpu", "cuda"] = Field(default="cpu")
    backing_vocal_model: str = Field(default="UVR_MDXNET_KARA_2.onnx")

    # Database & Redis
    database_url: str = Field(
        default="postgresql+psycopg://stemforge:stemforge@localhost:5432/stemforge"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")

    # Storage & Models
    data_dir: Path = Field(default=Path("./data"))
    model_cache_dir: Path = Field(default=Path("./models"))

    # Limits & Retention
    max_upload_mb: int = Field(default=200, ge=1)
    max_duration_seconds: int = Field(default=900, ge=1)
    max_queued_jobs: int = Field(default=20, ge=1)
    rate_limit_per_minute: int = Field(default=10, ge=1)
    job_ttl_hours: int = Field(default=24, ge=1)
    celery_concurrency: int = Field(default=1, ge=1)

    # CORS
    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:3000,http://localhost:8080"
    )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
