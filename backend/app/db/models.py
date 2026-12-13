from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETE = "complete"
    ERROR = "error"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ProcessingProfile(str, enum.Enum):
    FULL = "FULL"


class StemName(str, enum.Enum):
    VOCALS = "vocals"
    BACKING_VOCALS = "backing_vocals"
    BASS_GUITAR = "bass_guitar"
    DRUMS = "drums"
    GUITAR = "guitar"
    SYNTH = "synth"


STEM_METADATA: dict[StemName, dict[str, str]] = {
    StemName.VOCALS: {"label": "Lead Vocals", "color": "#00e5ff"},
    StemName.BACKING_VOCALS: {"label": "Backing Vocals", "color": "#7dd3fc"},
    StemName.BASS_GUITAR: {"label": "Bass Guitar", "color": "#a855f7"},
    StemName.DRUMS: {"label": "Drums", "color": "#f97316"},
    StemName.GUITAR: {"label": "Guitar", "color": "#84cc16"},
    StemName.SYNTH: {"label": "Synth", "color": "#ec4899"},
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_extension: Mapped[str] = mapped_column(String(16), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    sample_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    channels: Mapped[int | None] = mapped_column(Integer, nullable=True)

    profile: Mapped[ProcessingProfile] = mapped_column(
        SAEnum(ProcessingProfile, name="processing_profile_enum"),
        nullable=False,
        default=ProcessingProfile.FULL,
    )
    status: Mapped[JobStatus] = mapped_column(
        SAEnum(JobStatus, name="job_status_enum"),
        nullable=False,
        default=JobStatus.QUEUED,
        index=True,
    )
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stage: Mapped[str] = mapped_column(String(255), nullable=False, default="Queued")
    celery_task_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Musical metadata
    bpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    bpm_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    musical_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    key_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Diagnostics
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    stems: Mapped[list[StemArtifact]] = relationship(
        "StemArtifact",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="StemArtifact.id",
    )


class StemArtifact(Base):
    __tablename__ = "stem_artifacts"
    __table_args__ = (UniqueConstraint("job_id", "stem_name", name="uq_job_stem"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stem_name: Mapped[StemName] = mapped_column(
        SAEnum(StemName, name="stem_name_enum"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ready")
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    midi_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    midi_note_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_experimental: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    job: Mapped[Job] = relationship("Job", back_populates="stems")
