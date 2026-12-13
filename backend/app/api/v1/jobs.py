from __future__ import annotations

import logging
import re
import tempfile
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

import redis
from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    NotFoundError,
    PayloadTooLargeError,
    RateLimitError,
    ValidationError,
)
from app.core.security import sanitize_filename, validate_extension
from app.db.models import Job, JobStatus, ProcessingProfile
from app.db.session import get_db
from app.schemas.jobs import JobCreatedResponse, JobStatusResponse
from app.services.audio.ffmpeg import AudioValidationError, probe_audio
from app.services.events import (
    delete_job_stream,
    get_redis_client,
    publish_job_event,
    sse_event_generator,
)
from app.services.storage.local import LocalStorageBackend, get_storage
from app.tasks.celery_app import celery_app
from app.tasks.pipeline_task import process_audio_job

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

# Per-IP sliding window rate limiter (60s window)
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def _enforce_rate_limit(request: Request, settings: Settings) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    bucket = _rate_buckets[client_ip]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= settings.rate_limit_per_minute:
        raise RateLimitError(
            f"Rate limit exceeded ({settings.rate_limit_per_minute} uploads/minute)."
        )
    bucket.append(now)


def _validate_uuid(job_id: str) -> str:
    try:
        uuid.UUID(job_id)
    except ValueError as exc:
        raise ValidationError("Invalid job_id format; expected UUID.", code="invalid_job_id") from exc
    return job_id


def _get_job_or_404(db: Session, job_id: str) -> Job:
    _validate_uuid(job_id)
    job = db.get(Job, job_id)
    if job is None:
        raise NotFoundError(f"Job '{job_id}' not found.")
    return job


def _compute_queue_position(db: Session, job: Job) -> int | None:
    if job.status != JobStatus.QUEUED:
        return None
    count = db.scalar(
        select(func.count(Job.id)).where(
            Job.status == JobStatus.QUEUED,
            Job.created_at <= job.created_at,
        )
    )
    return int(count or 1)


def get_redis_dep(settings: Settings = Depends(get_settings)) -> redis.Redis:
    return get_redis_client(settings.redis_url)


def get_storage_dep(settings: Settings = Depends(get_settings)) -> LocalStorageBackend:
    return get_storage(settings.data_dir)


def enqueue_pipeline_task(job_id: str) -> str | None:
    async_result = process_audio_job.delay(job_id)
    return str(async_result.id) if async_result else None


@router.post(
    "",
    response_model=JobCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_job(
    request: Request,
    file: Annotated[UploadFile, File(description="Audio file (MP3, WAV, FLAC, M4A)")],
    profile: Annotated[ProcessingProfile, Form()] = ProcessingProfile.FULL,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: LocalStorageBackend = Depends(get_storage_dep),
    redis_client: redis.Redis = Depends(get_redis_dep),
) -> JobCreatedResponse:
    _enforce_rate_limit(request, settings)

    # Check queue capacity
    queued_count = int(
        db.scalar(select(func.count(Job.id)).where(Job.status == JobStatus.QUEUED)) or 0
    )
    if queued_count >= settings.max_queued_jobs:
        raise RateLimitError(
            f"Server queue is full ({settings.max_queued_jobs} queued jobs). Please try again shortly."
        )

    try:
        ext = validate_extension(file.filename)
    except ValueError as exc:
        raise ValidationError(str(exc), code="unsupported_format") from exc

    safe_name = sanitize_filename(file.filename)
    job_id = str(uuid.uuid4())
    max_bytes = settings.max_upload_bytes

    # Stream upload to a temp file first, aborting immediately if size exceeds limit
    tmp_path: Path | None = None
    total_bytes = 0
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp_path = Path(tmp.name)
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise PayloadTooLargeError(
                        f"File exceeds maximum allowed size of {settings.max_upload_mb} MB."
                    )
                tmp.write(chunk)

        if total_bytes == 0:
            raise ValidationError("Uploaded file is empty.", code="empty_file")

        # Probe audio via ffprobe/ffmpeg
        try:
            probe = probe_audio(tmp_path, max_duration_seconds=settings.max_duration_seconds)
        except AudioValidationError as exc:
            raise ValidationError(str(exc), code="invalid_audio") from exc

        # Atomically move into job storage directory
        storage.ensure_job_dirs(job_id)
        dest_path = storage.input_path(job_id, f"original{ext}")
        tmp_path.replace(dest_path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=settings.job_ttl_hours)

    job = Job(
        id=job_id,
        filename=safe_name,
        original_extension=ext,
        file_size_bytes=total_bytes,
        duration_seconds=round(probe.duration_seconds, 3),
        sample_rate=probe.sample_rate,
        channels=probe.channels,
        profile=profile,
        status=JobStatus.QUEUED,
        progress=0,
        stage="Queued for separation",
        warnings=[],
        created_at=now,
        updated_at=now,
        expires_at=expires_at,
    )
    db.add(job)
    db.commit()

    queue_pos = _compute_queue_position(db, job)

    try:
        publish_job_event(
            redis_client,
            job_id,
            "progress",
            {
                "status": JobStatus.QUEUED.value,
                "progress": 0,
                "stage": job.stage,
                "queue_position": queue_pos,
            },
            ttl_seconds=settings.job_ttl_hours * 3600,
        )
    except Exception as exc:
        logger.warning("Could not publish initial event to Redis: %s", exc)

    try:
        task_id = enqueue_pipeline_task(job_id)
        if task_id:
            job.celery_task_id = task_id
            db.commit()
    except Exception as exc:
        logger.warning("Celery enqueue skipped/failed for job %s: %s", job_id, exc)

    return JobCreatedResponse(
        job_id=job.id,
        filename=job.filename,
        duration_seconds=job.duration_seconds,
        status=job.status,
        profile=job.profile,
        queue_position=queue_pos,
        created_at=job.created_at,
        expires_at=job.expires_at,
    )


@router.get("/{job_id}", response_model=JobStatusResponse)
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
) -> JobStatusResponse:
    job = _get_job_or_404(db, job_id)
    return JobStatusResponse(
        job_id=job.id,
        filename=job.filename,
        file_size_bytes=job.file_size_bytes,
        duration_seconds=job.duration_seconds,
        sample_rate=job.sample_rate,
        channels=job.channels,
        profile=job.profile,
        status=job.status,
        progress=job.progress,
        stage=job.stage,
        queue_position=_compute_queue_position(db, job),
        bpm=job.bpm,
        bpm_confidence=job.bpm_confidence,
        musical_key=job.musical_key,
        key_confidence=job.key_confidence,
        stems_ready=job.status == JobStatus.COMPLETE and len(job.stems) == 6,
        warnings=list(job.warnings or []),
        error_message=job.error_message,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
        expires_at=job.expires_at,
    )


@router.get("/{job_id}/events")
async def stream_job_events(
    job_id: str,
    last_event_id_query: Annotated[str | None, Query(alias="last_event_id")] = None,
    last_event_id_header: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis_dep),
) -> StreamingResponse:
    job = _get_job_or_404(db, job_id)
    last_id = last_event_id_header or last_event_id_query

    snapshot = {
        "status": job.status.value,
        "progress": job.progress,
        "stage": job.stage,
        "queue_position": _compute_queue_position(db, job),
        "error_message": job.error_message,
    }

    return StreamingResponse(
        sse_event_generator(
            redis_client=redis_client,
            job_id=job_id,
            initial_snapshot=snapshot,
            last_event_id=last_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{job_id}/bundle")
def download_bundle(
    job_id: str,
    db: Session = Depends(get_db),
    storage: LocalStorageBackend = Depends(get_storage_dep),
) -> FileResponse:
    job = _get_job_or_404(db, job_id)
    if job.status != JobStatus.COMPLETE:
        raise ValidationError("Bundle is not ready until job completes.", code="job_not_complete")

    bundle = storage.bundle_path(job_id)
    if not bundle.exists():
        raise NotFoundError("ZIP bundle file not found on disk.")

    stem_base = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(job.filename).stem).strip("_") or "stems"
    return FileResponse(
        path=bundle,
        media_type="application/zip",
        filename=f"stemforge_{stem_base}.zip",
    )


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(
    job_id: str,
    db: Session = Depends(get_db),
    storage: LocalStorageBackend = Depends(get_storage_dep),
    redis_client: redis.Redis = Depends(get_redis_dep),
) -> Response:
    _validate_uuid(job_id)
    job = db.get(Job, job_id)
    if job is None:
        # Idempotent 204
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    if job.celery_task_id and job.status in (JobStatus.QUEUED, JobStatus.PROCESSING):
        try:
            celery_app.control.revoke(job.celery_task_id, terminate=True)
        except Exception as exc:
            logger.warning("Failed to revoke Celery task %s: %s", job.celery_task_id, exc)

    job.status = JobStatus.CANCELLED
    db.commit()

    try:
        publish_job_event(
            redis_client,
            job_id,
            "cancelled",
            {
                "status": JobStatus.CANCELLED.value,
                "progress": job.progress,
                "stage": "Cancelled",
                "queue_position": None,
            },
        )
    except Exception:
        pass

    storage.delete_job(job_id)
    try:
        delete_job_stream(redis_client, job_id)
    except Exception:
        pass

    db.delete(job)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
