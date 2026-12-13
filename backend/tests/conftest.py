from __future__ import annotations

import io
from pathlib import Path

import fakeredis
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1 import jobs as jobs_api
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.services.storage.local import LocalStorageBackend


def make_test_wav_bytes(duration_seconds: float = 1.5, sr: int = 44100, freq: float = 440.0) -> bytes:
    n_frames = int(duration_seconds * sr)
    t = np.arange(n_frames, dtype=np.float32) / float(sr)
    mono = (0.3 * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)
    stereo = np.column_stack([mono, mono])
    buf = io.BytesIO()
    sf.write(buf, stereo, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


@pytest.fixture()
def tmp_data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


@pytest.fixture()
def test_settings(tmp_data_dir: Path) -> Settings:
    return Settings(
        app_env="test",
        audio_pipeline_mode="mock",
        data_dir=tmp_data_dir,
        max_upload_mb=5,
        max_duration_seconds=10,
        max_queued_jobs=20,
        rate_limit_per_minute=100,
        job_ttl_hours=24,
    )


@pytest.fixture()
def db_session(tmp_path: Path) -> Session:
    db_file = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def fake_redis() -> fakeredis.FakeRedis:
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture()
def storage(tmp_data_dir: Path) -> LocalStorageBackend:
    return LocalStorageBackend(data_dir=tmp_data_dir)


@pytest.fixture()
def client(
    db_session: Session,
    fake_redis: fakeredis.FakeRedis,
    storage: LocalStorageBackend,
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    app = create_app()

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[jobs_api.get_redis_dep] = lambda: fake_redis
    app.dependency_overrides[jobs_api.get_storage_dep] = lambda: storage

    # Prevent real Celery broker connection during API tests
    monkeypatch.setattr(jobs_api, "enqueue_pipeline_task", lambda job_id: f"task-{job_id}")
    jobs_api._rate_buckets.clear()

    return TestClient(app)
