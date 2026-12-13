from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.security import ensure_within_directory


class LocalStorageBackend:
    """Local filesystem storage organized under {data_dir}/jobs/{job_id}/."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = (data_dir or get_settings().data_dir).resolve()
        self.jobs_root = self.data_dir / "jobs"
        self.jobs_root.mkdir(parents=True, exist_ok=True)

    def _validate_job_id(self, job_id: str) -> str:
        # Strict UUID validation prevents path traversal via job_id
        uuid.UUID(job_id)
        return job_id

    def job_dir(self, job_id: str) -> Path:
        validated = self._validate_job_id(job_id)
        return ensure_within_directory(self.jobs_root, self.jobs_root / validated)

    def input_path(self, job_id: str, filename: str) -> Path:
        base = self.job_dir(job_id) / "input"
        return ensure_within_directory(base, base / filename)

    def stem_path(self, job_id: str, stem_name: str) -> Path:
        base = self.job_dir(job_id) / "stems"
        return ensure_within_directory(base, base / f"{stem_name}.wav")

    def midi_path(self, job_id: str, stem_name: str) -> Path:
        base = self.job_dir(job_id) / "midi"
        return ensure_within_directory(base, base / f"{stem_name}.mid")

    def waveform_path(self, job_id: str, stem_name: str) -> Path:
        base = self.job_dir(job_id) / "waveforms"
        return ensure_within_directory(base, base / f"{stem_name}.json")

    def bundle_path(self, job_id: str) -> Path:
        validated = self._validate_job_id(job_id)
        base = self.job_dir(job_id) / "bundle"
        return ensure_within_directory(base, base / f"stemforge_{validated}.zip")

    def ensure_job_dirs(self, job_id: str) -> Path:
        root = self.job_dir(job_id)
        for sub in ("input", "work", "stems", "midi", "waveforms", "bundle"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        return root

    def delete_job(self, job_id: str) -> None:
        root = self.job_dir(job_id)
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)

    def is_writable(self) -> bool:
        try:
            self.jobs_root.mkdir(parents=True, exist_ok=True)
            probe = self.jobs_root / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return True
        except OSError:
            return False


def get_storage(data_dir: Path | None = None) -> LocalStorageBackend:
    return LocalStorageBackend(data_dir=data_dir)
