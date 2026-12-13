from __future__ import annotations

from pydantic import BaseModel, Field

from app.db.models import StemName


class StemInfoResponse(BaseModel):
    stem_name: StemName
    label: str
    color: str
    status: str
    wav_url: str
    midi_url: str
    waveform_url: str
    file_size_bytes: int
    duration_seconds: float | None = None
    midi_provider: str | None = None
    midi_note_count: int = 0
    is_experimental: bool = False
    warnings: list[str] = Field(default_factory=list)


class WaveformPeaksResponse(BaseModel):
    duration: float
    sample_rate: int
    peaks: list[float]
