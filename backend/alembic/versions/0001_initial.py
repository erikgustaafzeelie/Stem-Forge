"""Initial StemForge schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-13 00:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    processing_profile_enum = sa.Enum("FULL", name="processing_profile_enum")
    job_status_enum = sa.Enum(
        "queued",
        "processing",
        "complete",
        "error",
        "cancelled",
        "expired",
        name="job_status_enum",
    )
    stem_name_enum = sa.Enum(
        "vocals",
        "backing_vocals",
        "bass_guitar",
        "drums",
        "guitar",
        "synth",
        name="stem_name_enum",
    )

    op.create_table(
        "jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("original_extension", sa.String(length=16), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("sample_rate", sa.Integer(), nullable=True),
        sa.Column("channels", sa.Integer(), nullable=True),
        sa.Column("profile", processing_profile_enum, nullable=False, server_default="FULL"),
        sa.Column("status", job_status_enum, nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stage", sa.String(length=255), nullable=False, server_default="Queued"),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("bpm", sa.Float(), nullable=True),
        sa.Column("bpm_confidence", sa.Float(), nullable=True),
        sa.Column("musical_key", sa.String(length=32), nullable=True),
        sa.Column("key_confidence", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_jobs_status", "jobs", ["status"])
    op.create_index("ix_jobs_expires_at", "jobs", ["expires_at"])

    op.create_table(
        "stem_artifacts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "job_id",
            sa.String(length=36),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stem_name", stem_name_enum, nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ready"),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("midi_provider", sa.String(length=64), nullable=True),
        sa.Column("midi_note_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_experimental", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.UniqueConstraint("job_id", "stem_name", name="uq_job_stem"),
    )
    op.create_index("ix_stem_artifacts_job_id", "stem_artifacts", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_stem_artifacts_job_id", table_name="stem_artifacts")
    op.drop_table("stem_artifacts")
    op.drop_index("ix_jobs_expires_at", table_name="jobs")
    op.drop_index("ix_jobs_status", table_name="jobs")
    op.drop_table("jobs")
