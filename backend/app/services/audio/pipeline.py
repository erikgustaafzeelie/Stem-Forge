from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from app.core.config import Settings
from app.db.models import StemName
from app.services.audio.analysis import MusicalAnalysisResult, analyze_bpm_and_key
from app.services.audio.ffmpeg import convert_to_canonical_wav
from app.services.audio.peaks import compute_waveform_peaks
from app.services.audio.providers import (
    BackingVocalProvider,
    BasicPitchMidiProvider,
    DemucsProvider,
    DrumMidiProvider,
    MidiProvider,
    MockBackingVocalProvider,
    MockDemucsProvider,
    MockMidiProvider,
    OnsetDrumMidiProvider,
    RealBackingVocalProvider,
    RealDemucsProvider,
)
from app.services.bundle import build_job_bundle
from app.services.storage.local import LocalStorageBackend

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, str], None]

TARGET_SAMPLE_RATE = 44100
TARGET_CHANNELS = 2


@dataclass
class StemPipelineArtifact:
    stem_name: StemName
    wav_path: Path
    midi_path: Path
    waveform_path: Path
    file_size_bytes: int
    duration_seconds: float
    midi_provider: str
    midi_note_count: int
    is_experimental: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class PipelineResult:
    analysis: MusicalAnalysisResult
    stems: dict[StemName, StemPipelineArtifact]
    bundle_path: Path
    warnings: list[str] = field(default_factory=list)


def _load_stereo_float32(wav_path: Path) -> tuple[np.ndarray, int]:
    data, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    if data.shape[1] == 1:
        data = np.column_stack([data[:, 0], data[:, 0]])
    elif data.shape[1] > 2:
        data = data[:, :2]
    return data, int(sr)


def _pad_or_trim(audio: np.ndarray, target_frames: int) -> np.ndarray:
    current = audio.shape[0]
    if current == target_frames:
        return audio
    if current > target_frames:
        return audio[:target_frames, :]
    pad = np.zeros((target_frames - current, audio.shape[1]), dtype=audio.dtype)
    return np.vstack([audio, pad])


def assemble_synth_stem(piano_wav: Path, other_wav: Path, output_wav: Path) -> bool:
    """Sum piano + other in float32 with safety peak limiting only if |sample| > 1.0.

    Returns True if peak limiting was applied.
    """
    piano, sr_p = _load_stereo_float32(piano_wav)
    other, sr_o = _load_stereo_float32(other_wav)
    if sr_p != sr_o:
        raise ValueError(f"Sample rate mismatch summing synth stem: {sr_p} vs {sr_o}")

    target_frames = max(piano.shape[0], other.shape[0])
    piano = _pad_or_trim(piano, target_frames)
    other = _pad_or_trim(other, target_frames)

    combined = piano + other
    peak = float(np.max(np.abs(combined))) if combined.size > 0 else 0.0
    limited = False
    if peak > 1.0:
        combined = combined / peak
        limited = True

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_wav), combined, sr_p, subtype="PCM_16")
    return limited


def create_providers(
    settings: Settings,
) -> tuple[DemucsProvider, BackingVocalProvider, MidiProvider, DrumMidiProvider]:
    if settings.audio_pipeline_mode == "mock":
        return (
            MockDemucsProvider(),
            MockBackingVocalProvider(),
            MockMidiProvider(),
            OnsetDrumMidiProvider(),
        )
    return (
        RealDemucsProvider(device=settings.device),
        RealBackingVocalProvider(
            model_name=settings.backing_vocal_model,
            model_dir=settings.model_cache_dir / "audio-separator",
            device=settings.device,
        ),
        BasicPitchMidiProvider(),
        OnsetDrumMidiProvider(),
    )


def run_separation_pipeline(
    job_id: str,
    original_input_path: Path,
    filename: str,
    storage: LocalStorageBackend,
    settings: Settings,
    progress_cb: ProgressCallback | None = None,
    demucs_provider: DemucsProvider | None = None,
    backing_vocal_provider: BackingVocalProvider | None = None,
    midi_provider: MidiProvider | None = None,
    drum_midi_provider: DrumMidiProvider | None = None,
) -> PipelineResult:
    """Execute the full 7-step StemForge separation, MIDI, peaks, and bundling pipeline."""

    def report(pct: int, stage: str) -> None:
        if progress_cb:
            progress_cb(pct, stage)

    if any(p is None for p in (demucs_provider, backing_vocal_provider, midi_provider, drum_midi_provider)):
        d_prov, bv_prov, m_prov, dm_prov = create_providers(settings)
        demucs_provider = demucs_provider or d_prov
        backing_vocal_provider = backing_vocal_provider or bv_prov
        midi_provider = midi_provider or m_prov
        drum_midi_provider = drum_midi_provider or dm_prov

    assert demucs_provider is not None
    assert backing_vocal_provider is not None
    assert midi_provider is not None
    assert drum_midi_provider is not None

    job_root = storage.ensure_job_dirs(job_id)
    work_dir = job_root / "work"
    stems_dir = job_root / "stems"
    midi_dir = job_root / "midi"
    warnings: list[str] = []

    # Step 1: Canonical WAV conversion (0% -> 5%)
    report(3, "Converting input to canonical 44.1 kHz stereo WAV")
    canonical_wav = storage.input_path(job_id, "canonical.wav")
    convert_to_canonical_wav(
        original_input_path,
        canonical_wav,
        sample_rate=TARGET_SAMPLE_RATE,
        channels=TARGET_CHANNELS,
    )
    canonical_info = sf.info(str(canonical_wav))
    target_frames = canonical_info.frames
    report(5, "Audio normalized and validated")

    # Step 2: Metadata Analysis (5% -> 15%)
    report(8, "Analyzing BPM and musical key")
    analysis = analyze_bpm_and_key(canonical_wav)
    report(15, "Metadata analysis complete")

    # Step 3: Primary Separation — Demucs htdemucs_6s (15% -> 45%)
    report(18, f"Separating primary stems ({demucs_provider.model_name})")
    demucs_out = demucs_provider.separate(canonical_wav, work_dir / "demucs")
    report(45, "Primary 6-stem separation complete")

    # Step 4: Backing-Vocal Separation (45% -> 65%)
    report(48, f"Separating lead & backing vocals ({backing_vocal_provider.model_name})")
    bv_out = backing_vocal_provider.separate(demucs_out.vocals, work_dir / "backing_vocals")
    warnings.extend(bv_out.warnings)
    report(65, "Lead and backing vocal separation complete")

    # Step 5: Final Stem Assembly & Alignment (65% -> 75%)
    report(68, "Assembling and aligning final 6 stems")
    raw_stem_sources: dict[StemName, Path] = {
        StemName.VOCALS: bv_out.lead_vocals,
        StemName.BACKING_VOCALS: bv_out.backing_vocals,
        StemName.BASS_GUITAR: demucs_out.bass,
        StemName.DRUMS: demucs_out.drums,
        StemName.GUITAR: demucs_out.guitar,
    }

    stem_warnings: dict[StemName, list[str]] = {s: [] for s in StemName}
    if bv_out.warnings:
        stem_warnings[StemName.BACKING_VOCALS].extend(bv_out.warnings)

    for stem_name, src_path in raw_stem_sources.items():
        data, sr = _load_stereo_float32(src_path)
        data = _pad_or_trim(data, target_frames)
        dst_path = storage.stem_path(job_id, stem_name.value)
        sf.write(str(dst_path), data, sr, subtype="PCM_16")

    # Synth = piano + other with safety peak check
    synth_dst = storage.stem_path(job_id, StemName.SYNTH.value)
    peak_limited = assemble_synth_stem(demucs_out.piano, demucs_out.other, synth_dst)
    # Ensure exact frame count alignment
    synth_data, synth_sr = _load_stereo_float32(synth_dst)
    if synth_data.shape[0] != target_frames:
        synth_data = _pad_or_trim(synth_data, target_frames)
        sf.write(str(synth_dst), synth_data, synth_sr, subtype="PCM_16")

    stem_warnings[StemName.SYNTH].append(
        "Synth stem is a composite of Demucs piano + other stems and may contain non-synth instruments."
    )
    if peak_limited:
        stem_warnings[StemName.SYNTH].append(
            "Peak limiting was applied during piano + other summation to prevent digital clipping."
        )
    report(75, "All 6 stems aligned at 44.1 kHz stereo")

    # Step 6: MIDI Generation (75% -> 90%)
    stem_order = [
        StemName.VOCALS,
        StemName.BACKING_VOCALS,
        StemName.BASS_GUITAR,
        StemName.DRUMS,
        StemName.GUITAR,
        StemName.SYNTH,
    ]
    artifacts: dict[StemName, StemPipelineArtifact] = {}
    for idx, stem_name in enumerate(stem_order):
        pct = 75 + int(((idx + 1) / len(stem_order)) * 15)
        report(min(89, pct - 1), f"Generating MIDI: {stem_name.value}")
        wav_path = storage.stem_path(job_id, stem_name.value)
        midi_path = storage.midi_path(job_id, stem_name.value)

        if stem_name == StemName.DRUMS:
            midi_res = drum_midi_provider.transcribe(wav_path, midi_path, bpm=analysis.bpm)
        else:
            midi_res = midi_provider.transcribe(wav_path, midi_path, bpm=analysis.bpm)

        s_info = sf.info(str(wav_path))
        per_stem_warns = list(stem_warnings[stem_name]) + list(midi_res.warnings)

        artifacts[stem_name] = StemPipelineArtifact(
            stem_name=stem_name,
            wav_path=wav_path,
            midi_path=midi_path,
            waveform_path=storage.waveform_path(job_id, stem_name.value),
            file_size_bytes=wav_path.stat().st_size,
            duration_seconds=round(s_info.frames / float(s_info.samplerate), 4),
            midi_provider=midi_res.provider,
            midi_note_count=midi_res.note_count,
            is_experimental=midi_res.is_experimental,
            warnings=per_stem_warns,
        )
    report(90, "MIDI transcription complete")

    # Step 7: Waveform Peaks & ZIP Bundle (90% -> 100%)
    report(92, "Computing waveform peaks")
    for stem_name in stem_order:
        art = artifacts[stem_name]
        compute_waveform_peaks(art.wav_path, art.waveform_path)

    report(96, "Packaging ZIP bundle")
    manifest = {
        "job_id": job_id,
        "filename": filename,
        "duration_seconds": round(target_frames / float(TARGET_SAMPLE_RATE), 4),
        "sample_rate": TARGET_SAMPLE_RATE,
        "channels": TARGET_CHANNELS,
        "bpm": analysis.bpm,
        "bpm_confidence": analysis.bpm_confidence,
        "musical_key": analysis.musical_key,
        "key_confidence": analysis.key_confidence,
        "models": {
            "primary_separation": demucs_provider.model_name,
            "backing_vocals": backing_vocal_provider.model_name,
            "pitched_midi": midi_provider.provider_name,
            "drum_midi": drum_midi_provider.provider_name,
        },
        "warnings": warnings,
        "stems": {
            s.value: {
                "file": f"stems/{s.value}.wav",
                "midi": f"midi/{s.value}.mid",
                "midi_provider": artifacts[s].midi_provider,
                "midi_note_count": artifacts[s].midi_note_count,
                "is_experimental": artifacts[s].is_experimental,
                "warnings": artifacts[s].warnings,
            }
            for s in stem_order
        },
    }
    bundle_path = build_job_bundle(
        bundle_path=storage.bundle_path(job_id),
        stems_dir=stems_dir,
        midi_dir=midi_dir,
        manifest=manifest,
    )

    # Final verification
    for stem_name in stem_order:
        art = artifacts[stem_name]
        assert art.wav_path.exists(), f"Missing WAV: {art.wav_path}"
        assert art.midi_path.exists(), f"Missing MIDI: {art.midi_path}"
        assert art.waveform_path.exists(), f"Missing waveform: {art.waveform_path}"
    assert bundle_path.exists(), f"Missing bundle: {bundle_path}"

    report(100, "Complete")
    return PipelineResult(
        analysis=analysis,
        stems=artifacts,
        bundle_path=bundle_path,
        warnings=warnings,
    )
