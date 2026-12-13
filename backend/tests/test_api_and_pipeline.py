from __future__ import annotations

import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fakeredis
import mido
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Job, JobStatus, StemArtifact, StemName
from app.services.audio.pipeline import assemble_synth_stem, run_separation_pipeline
from app.services.audio.providers import ModelConfigurationError, RealBackingVocalProvider
from app.services.cleanup import reap_expired_jobs
from app.services.events import publish_job_event, read_events_since
from app.services.storage.local import LocalStorageBackend
from tests.conftest import make_test_wav_bytes


# ---------------------------------------------------------------------------
# 1. Upload Validation Tests
# ---------------------------------------------------------------------------


def test_upload_rejects_unsupported_extension(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("notes.txt", b"not audio", "text/plain")},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["code"] == "unsupported_format"


def test_upload_rejects_corrupt_audio(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("corrupt.wav", b"not a real wav header at all", "audio/wav")},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_audio"


def test_upload_rejects_oversized_file(client: TestClient, test_settings: Settings) -> None:
    # test_settings.max_upload_mb == 5 MB
    oversized = b"\x00" * (6 * 1024 * 1024)
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("huge.wav", oversized, "audio/wav")},
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "payload_too_large"


def test_upload_rejects_duration_over_limit(client: TestClient) -> None:
    # test_settings.max_duration_seconds == 10s
    wav_12s = make_test_wav_bytes(duration_seconds=12.0, sr=8000)
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("too_long.wav", wav_12s, "audio/wav")},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_audio"
    assert "exceeds maximum" in resp.json()["error"]["message"]


# ---------------------------------------------------------------------------
# 2. Pipeline & Provider Mapping Tests
# ---------------------------------------------------------------------------


def test_full_pipeline_creates_6_stems_midis_peaks_and_bundle(
    storage: LocalStorageBackend,
    test_settings: Settings,
) -> None:
    job_id = "11111111-1111-4111-8111-111111111111"
    storage.ensure_job_dirs(job_id)
    orig = storage.input_path(job_id, "original.wav")
    orig.write_bytes(make_test_wav_bytes(duration_seconds=1.5))

    progress_history: list[int] = []
    result = run_separation_pipeline(
        job_id=job_id,
        original_input_path=orig,
        filename="demo_song.wav",
        storage=storage,
        settings=test_settings,
        progress_cb=lambda pct, _stage: progress_history.append(pct),
    )

    # Monotonic progress ending at 100
    assert progress_history == sorted(progress_history)
    assert progress_history[-1] == 100

    # All 6 stems exist with identical sample rate, channels, and frame length
    assert set(result.stems.keys()) == set(StemName)
    frame_counts = set()
    for stem_name, art in result.stems.items():
        assert art.wav_path.exists()
        assert art.midi_path.exists()
        assert art.waveform_path.exists()

        info = sf.info(str(art.wav_path))
        assert info.samplerate == 44100
        assert info.channels == 2
        frame_counts.add(info.frames)

        # Valid Standard MIDI file
        mid = mido.MidiFile(str(art.midi_path))
        assert len(mid.tracks) >= 1

        # Valid waveform peaks JSON
        wf = json.loads(art.waveform_path.read_text(encoding="utf-8"))
        assert wf["sample_rate"] == 44100
        assert len(wf["peaks"]) > 0
        assert all(-1.0 <= p <= 1.0 for p in wf["peaks"])

    assert len(frame_counts) == 1

    # Drums MIDI is explicitly marked experimental
    assert result.stems[StemName.DRUMS].is_experimental is True

    # ZIP bundle contains 6 WAVs (ZIP_STORED), 6 MIDIs, and manifest.json
    assert result.bundle_path.exists()
    with zipfile.ZipFile(result.bundle_path, "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        for s in StemName:
            assert f"stems/{s.value}.wav" in names
            assert f"midi/{s.value}.mid" in names
            assert zf.getinfo(f"stems/{s.value}.wav").compress_type == zipfile.ZIP_STORED
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["job_id"] == job_id
        assert len(manifest["stems"]) == 6


def test_backing_vocal_semantic_mapping_and_missing_model_error(tmp_path: Path) -> None:
    provider = RealBackingVocalProvider(model_name="UVR_MDXNET_KARA_2.onnx")

    # Explicit mapping: (Vocals) -> lead, (Instrumental) -> backing
    lead, backing = provider._map_separator_outputs(
        [
            "vocals_(Vocals)_UVR_MDXNET_KARA_2.wav",
            "vocals_(Instrumental)_UVR_MDXNET_KARA_2.wav",
        ],
        tmp_path,
    )
    assert "(Vocals)" in lead.name
    assert "(Instrumental)" in backing.name

    # Ambiguous output names must fail explicitly rather than guessing
    with pytest.raises(ModelConfigurationError):
        provider._map_separator_outputs(["stem_a.wav", "stem_b.wav"], tmp_path)


def test_synth_summation_applies_peak_limiter_only_above_0dbfs(tmp_path: Path) -> None:
    sr = 44100
    hot = np.full((1000, 2), 0.8, dtype=np.float32)
    p1 = tmp_path / "piano.wav"
    p2 = tmp_path / "other.wav"
    out = tmp_path / "synth.wav"
    sf.write(str(p1), hot, sr, subtype="PCM_16")
    sf.write(str(p2), hot, sr, subtype="PCM_16")

    limited = assemble_synth_stem(p1, p2, out)
    assert limited is True
    data, _ = sf.read(str(out), dtype="float32")
    assert float(np.max(np.abs(data))) <= 1.0


# ---------------------------------------------------------------------------
# 3. HTTP Range Streaming Tests
# ---------------------------------------------------------------------------


def test_audio_endpoint_supports_http_range_206(
    client: TestClient,
    db_session: Session,
    storage: LocalStorageBackend,
    test_settings: Settings,
) -> None:
    # Create job via API
    wav_bytes = make_test_wav_bytes(duration_seconds=1.0)
    create_resp = client.post(
        "/api/v1/jobs",
        files={"file": ("track.wav", wav_bytes, "audio/wav")},
    )
    assert create_resp.status_code == 201
    job_id = create_resp.json()["job_id"]

    # Run pipeline synchronously
    orig = storage.input_path(job_id, "original.wav")
    result = run_separation_pipeline(
        job_id=job_id,
        original_input_path=orig,
        filename="track.wav",
        storage=storage,
        settings=test_settings,
    )
    job = db_session.get(Job, job_id)
    assert job is not None
    job.status = JobStatus.COMPLETE
    job.progress = 100
    for s, art in result.stems.items():
        db_session.add(
            StemArtifact(
                job_id=job_id,
                stem_name=s,
                status="ready",
                file_size_bytes=art.file_size_bytes,
                duration_seconds=art.duration_seconds,
                midi_provider=art.midi_provider,
                midi_note_count=art.midi_note_count,
                is_experimental=art.is_experimental,
                warnings=art.warnings,
            )
        )
    db_session.commit()

    # Request Range: bytes=0-1023
    range_resp = client.get(
        f"/api/v1/jobs/{job_id}/stems/vocals/audio",
        headers={"Range": "bytes=0-1023"},
    )
    assert range_resp.status_code == 206
    assert range_resp.headers["accept-ranges"] == "bytes"
    assert range_resp.headers["content-range"].startswith("bytes 0-1023/")
    assert len(range_resp.content) == 1024

    # Stems list returns all 6 stems
    stems_resp = client.get(f"/api/v1/jobs/{job_id}/stems")
    assert stems_resp.status_code == 200
    assert len(stems_resp.json()) == 6


# ---------------------------------------------------------------------------
# 4. SSE & Redis Streams Replay Tests
# ---------------------------------------------------------------------------


def test_redis_streams_replay_with_last_event_id(fake_redis: fakeredis.FakeRedis) -> None:
    job_id = "22222222-2222-4222-8222-222222222222"
    id1 = publish_job_event(
        fake_redis, job_id, "progress", {"status": "processing", "progress": 10, "stage": "A"}
    )
    id2 = publish_job_event(
        fake_redis, job_id, "progress", {"status": "processing", "progress": 50, "stage": "B"}
    )
    id3 = publish_job_event(
        fake_redis, job_id, "complete", {"status": "complete", "progress": 100, "stage": "Done"}
    )

    replayed = read_events_since(fake_redis, job_id, last_event_id=id1)
    assert [entry_id for entry_id, _, _ in replayed] == [id2, id3]
    assert replayed[-1][1] == "complete"
    assert replayed[-1][2]["progress"] == 100


# ---------------------------------------------------------------------------
# 5. Cleanup & Cancellation Tests
# ---------------------------------------------------------------------------


def test_delete_job_removes_artifacts_and_is_idempotent(
    client: TestClient,
    storage: LocalStorageBackend,
) -> None:
    wav_bytes = make_test_wav_bytes(duration_seconds=1.0)
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("cancel_me.wav", wav_bytes, "audio/wav")},
    )
    assert resp.status_code == 201
    job_id = resp.json()["job_id"]
    assert storage.job_dir(job_id).exists()

    del1 = client.delete(f"/api/v1/jobs/{job_id}")
    assert del1.status_code == 204
    assert not storage.job_dir(job_id).exists()

    # Idempotent second delete
    del2 = client.delete(f"/api/v1/jobs/{job_id}")
    assert del2.status_code == 204


def test_ttl_reaper_deletes_expired_but_preserves_active_jobs(
    db_session: Session,
    storage: LocalStorageBackend,
    fake_redis: fakeredis.FakeRedis,
) -> None:
    now = datetime.now(timezone.utc)
    expired_id = "33333333-3333-4333-8333-333333333333"
    active_id = "44444444-4444-4444-8444-444444444444"

    storage.ensure_job_dirs(expired_id)
    storage.ensure_job_dirs(active_id)

    db_session.add(
        Job(
            id=expired_id,
            filename="old.wav",
            original_extension=".wav",
            file_size_bytes=100,
            status=JobStatus.COMPLETE,
            progress=100,
            stage="Complete",
            warnings=[],
            created_at=now - timedelta(hours=30),
            updated_at=now - timedelta(hours=30),
            expires_at=now - timedelta(hours=1),
        )
    )
    db_session.add(
        Job(
            id=active_id,
            filename="running.wav",
            original_extension=".wav",
            file_size_bytes=100,
            status=JobStatus.PROCESSING,
            progress=40,
            stage="Separating",
            warnings=[],
            created_at=now - timedelta(hours=30),
            updated_at=now,
            expires_at=now - timedelta(hours=1),
        )
    )
    db_session.commit()

    reaped = reap_expired_jobs(db=db_session, storage=storage, redis_client=fake_redis, now=now)
    assert reaped == 1
    assert db_session.get(Job, expired_id) is None
    assert not storage.job_dir(expired_id).exists()

    # Active job is untouched
    assert db_session.get(Job, active_id) is not None
    assert storage.job_dir(active_id).exists()
