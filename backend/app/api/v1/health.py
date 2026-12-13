from __future__ import annotations

import redis
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.jobs import get_redis_dep, get_storage_dep
from app.db.session import get_db
from app.schemas.common import HealthCheckComponent, HealthLiveResponse, HealthReadyResponse
from app.services.audio.ffmpeg import is_ffmpeg_available
from app.services.storage.local import LocalStorageBackend

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=HealthLiveResponse)
def health_live() -> HealthLiveResponse:
    return HealthLiveResponse(status="ok")


@router.get("/ready", response_model=HealthReadyResponse)
def health_ready(
    response: Response,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis_dep),
    storage: LocalStorageBackend = Depends(get_storage_dep),
) -> HealthReadyResponse:
    checks: dict[str, HealthCheckComponent] = {}

    # PostgreSQL / DB
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = HealthCheckComponent(ok=True)
    except Exception as exc:
        checks["database"] = HealthCheckComponent(ok=False, detail=str(exc))

    # Redis
    try:
        redis_client.ping()
        checks["redis"] = HealthCheckComponent(ok=True)
    except Exception as exc:
        checks["redis"] = HealthCheckComponent(ok=False, detail=str(exc))

    # FFmpeg
    ffmpeg_ok = is_ffmpeg_available()
    checks["ffmpeg"] = HealthCheckComponent(
        ok=ffmpeg_ok, detail=None if ffmpeg_ok else "ffmpeg binary not found in PATH"
    )

    # Storage
    storage_ok = storage.is_writable()
    checks["storage"] = HealthCheckComponent(
        ok=storage_ok, detail=None if storage_ok else "storage directory is not writable"
    )

    all_ok = all(c.ok for c in checks.values())
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthReadyResponse(status="ready" if all_ok else "degraded", checks=checks)
