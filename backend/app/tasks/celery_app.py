from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "stemforge",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.pipeline_task", "app.tasks.cleanup_task"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_track_started=True,
    beat_schedule={
        "reap-expired-jobs-every-15-min": {
            "task": "app.tasks.cleanup_task.reap_expired_jobs_task",
            "schedule": crontab(minute="*/15"),
        },
    },
)
