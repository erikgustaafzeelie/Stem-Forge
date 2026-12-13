from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.db.models import JobStatus, ProcessingProfile


class JobCreatedResponse(BaseModel):
    job_id: str
    filename: str
    duration_seconds: float | None
    status: JobStatus
    profile: ProcessingProfile
    queue_position: int | None
    created_at: datetime
    expires_at: datetime


class JobStatusResponse(BaseModel):
    job_id: str
    filename: str
    file_size_bytes: int
    duration_seconds: float | None
    sample_rate: int | None
    channels: int | None
    profile: ProcessingProfile
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    stage: str
    queue_position: int | None = None
    bpm: float | None = None
    bpm_confidence: float | None = None
    musical_key: str | None = None
    key_confidence: float | None = None
    stems_ready: bool = False
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    expires_at: datetime


class JobProgressEvent(BaseModel):
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    stage: str
    queue_position: int | None = None
    error_message: str | None = None
