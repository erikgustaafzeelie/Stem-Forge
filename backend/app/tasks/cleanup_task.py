from __future__ import annotations

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.cleanup import reap_expired_jobs
from app.services.events import get_redis_client
from app.services.storage.local import LocalStorageBackend
from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.cleanup_task.reap_expired_jobs_task")
def reap_expired_jobs_task() -> int:
    settings = get_settings()
    storage = LocalStorageBackend(data_dir=settings.data_dir)
    redis_client = get_redis_client(settings.redis_url)
    db = SessionLocal()
    try:
        return reap_expired_jobs(db=db, storage=storage, redis_client=redis_client)
    finally:
        db.close()
