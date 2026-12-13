from __future__ import annotations

import logging
from datetime import datetime, timezone

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Job, JobStatus
from app.services.events import delete_job_stream
from app.services.storage.local import LocalStorageBackend

logger = logging.getLogger(__name__)

# Active states that must never be reaped while running
ACTIVE_JOB_STATUSES = (JobStatus.QUEUED, JobStatus.PROCESSING)


def reap_expired_jobs(
    db: Session,
    storage: LocalStorageBackend,
    redis_client: redis.Redis | None = None,
    now: datetime | None = None,
) -> int:
    """Delete artifacts and mark expired for non-active jobs past expires_at."""
    cutoff = now or datetime.now(timezone.utc)
    stmt = select(Job).where(
        Job.expires_at <= cutoff,
        Job.status.notin_(ACTIVE_JOB_STATUSES),
    )
    expired_jobs = list(db.scalars(stmt).all())
    reaped = 0

    for job in expired_jobs:
        try:
            storage.delete_job(job.id)
        except Exception as exc:
            logger.warning("Failed to delete storage for expired job %s: %s", job.id, exc)

        if redis_client is not None:
            try:
                delete_job_stream(redis_client, job.id)
            except Exception as exc:
                logger.warning("Failed to delete stream for expired job %s: %s", job.id, exc)

        db.delete(job)
        reaped += 1

    if reaped > 0:
        db.commit()
        logger.info("Reaped %d expired jobs", reaped)
    return reaped
