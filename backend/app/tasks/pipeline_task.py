from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.core.config import get_settings
from app.db.models import Job, JobStatus, StemArtifact
from app.db.session import SessionLocal
from app.services.audio.pipeline import run_separation_pipeline
from app.services.events import get_redis_client, publish_job_event
from app.services.storage.local import LocalStorageBackend
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


def execute_job_pipeline(job_id: str) -> None:
    """Core job execution function (callable from Celery worker or synchronously in tests)."""
    settings = get_settings()
    storage = LocalStorageBackend(data_dir=settings.data_dir)
    redis_client = get_redis_client(settings.redis_url)

    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if job is None:
            logger.warning("Job %s not found; skipping.", job_id)
            return
        if job.status in (JobStatus.CANCELLED, JobStatus.EXPIRED):
            logger.info("Job %s is %s; skipping.", job_id, job.status.value)
            return

        job.status = JobStatus.PROCESSING
        job.progress = max(job.progress, 1)
        job.stage = "Starting separation pipeline"
        db.commit()

        publish_job_event(
            redis_client,
            job_id,
            "progress",
            {
                "status": JobStatus.PROCESSING.value,
                "progress": job.progress,
                "stage": job.stage,
                "queue_position": None,
            },
        )

        last_progress = job.progress

        def on_progress(pct: int, stage: str) -> None:
            nonlocal last_progress
            # Enforce monotonic progress
            clamped = max(last_progress, min(100, int(pct)))
            last_progress = clamped

            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                raise RuntimeError("Job was cancelled by user.")

            job.progress = clamped
            job.stage = stage
            db.commit()

            publish_job_event(
                redis_client,
                job_id,
                "progress",
                {
                    "status": JobStatus.PROCESSING.value,
                    "progress": clamped,
                    "stage": stage,
                    "queue_position": None,
                },
            )

        original_path = storage.input_path(job_id, f"original{job.original_extension}")
        result = run_separation_pipeline(
            job_id=job_id,
            original_input_path=original_path,
            filename=job.filename,
            storage=storage,
            settings=settings,
            progress_cb=on_progress,
        )

        # Persist stem artifacts
        job.stems.clear()
        db.flush()
        for stem_name, art in result.stems.items():
            db.add(
                StemArtifact(
                    job_id=job.id,
                    stem_name=stem_name,
                    status="ready",
                    file_size_bytes=art.file_size_bytes,
                    duration_seconds=art.duration_seconds,
                    midi_provider=art.midi_provider,
                    midi_note_count=art.midi_note_count,
                    is_experimental=art.is_experimental,
                    warnings=art.warnings,
                )
            )

        job.bpm = result.analysis.bpm
        job.bpm_confidence = result.analysis.bpm_confidence
        job.musical_key = result.analysis.musical_key
        job.key_confidence = result.analysis.key_confidence
        job.warnings = result.warnings
        job.progress = 100
        job.stage = "Complete"
        job.status = JobStatus.COMPLETE
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

        publish_job_event(
            redis_client,
            job_id,
            "complete",
            {
                "status": JobStatus.COMPLETE.value,
                "progress": 100,
                "stage": "Complete",
                "queue_position": None,
            },
        )
    except Exception as exc:
        logger.exception("Job %s failed: %s", job_id, exc)
        db.rollback()
        job = db.get(Job, job_id)
        if job is not None and job.status != JobStatus.CANCELLED:
            job.status = JobStatus.ERROR
            job.error_message = str(exc)
            job.stage = "Error"
            db.commit()
            publish_job_event(
                redis_client,
                job_id,
                "error",
                {
                    "status": JobStatus.ERROR.value,
                    "progress": job.progress,
                    "stage": "Error",
                    "queue_position": None,
                    "error_message": str(exc),
                },
            )
        raise
    finally:
        db.close()


@celery_app.task(name="app.tasks.pipeline_task.process_audio_job", bind=True)
def process_audio_job(self, job_id: str) -> None:
    execute_job_pipeline(job_id)
