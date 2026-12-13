from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

# Krumhansl-Schmuckler tonal hierarchy profiles (C major and C minor)
_MAJOR_PROFILE = np.array(
    [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
    dtype=np.float64,
)
_MINOR_PROFILE = np.array(
    [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17],
    dtype=np.float64,
)
_PITCH_CLASSES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


@dataclass(frozen=True)
class MusicalAnalysisResult:
    bpm: float | None
    bpm_confidence: float | None
    musical_key: str | None
    key_confidence: float | None


def _pearson_corr(a: np.ndarray, b: np.ndarray) -> float:
    a_centered = a - np.mean(a)
    b_centered = b - np.mean(b)
    denom = float(np.linalg.norm(a_centered) * np.linalg.norm(b_centered))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a_centered, b_centered) / denom)


def analyze_bpm_and_key(wav_path: Path) -> MusicalAnalysisResult:
    """Estimate BPM and musical key with confidence scores.

    Returns None for key/BPM if audio is near-silent or correlation confidence < 0.25.
    """
    audio, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    mono = np.mean(audio, axis=1)

    rms = float(np.sqrt(np.mean(mono**2))) if mono.size > 0 else 0.0
    if rms < 1e-4 or mono.size < sr // 2:
        return MusicalAnalysisResult(
            bpm=None,
            bpm_confidence=None,
            musical_key=None,
            key_confidence=None,
        )

    # Downsample to 22050 Hz for fast librosa analysis
    target_sr = 22050
    if sr != target_sr:
        y = librosa.resample(mono, orig_sr=sr, target_sr=target_sr)
    else:
        y = mono

    # BPM estimation
    bpm_val: float | None = None
    bpm_conf: float | None = None
    try:
        onset_env = librosa.onset.onset_strength(y=y, sr=target_sr)
        tempo, beats = librosa.beat.beat_track(onset_envelope=onset_env, sr=target_sr)
        tempo_scalar = float(np.atleast_1d(tempo)[0])
        if 30.0 <= tempo_scalar <= 260.0 and len(beats) >= 2:
            # Confidence from normalized beat-strength regularity
            beat_strengths = onset_env[np.clip(beats, 0, len(onset_env) - 1)]
            mean_env = float(np.mean(onset_env)) + 1e-6
            raw_conf = float(np.mean(beat_strengths) / (mean_env * 2.5))
            bpm_conf = round(max(0.0, min(1.0, raw_conf)), 3)
            if bpm_conf >= 0.25:
                bpm_val = round(tempo_scalar, 1)
            else:
                bpm_conf = None
    except Exception:
        bpm_val = None
        bpm_conf = None

    # Key estimation via chroma_cqt + Krumhansl-Schmuckler profiles
    key_val: str | None = None
    key_conf: float | None = None
    try:
        chroma = librosa.feature.chroma_cqt(y=y, sr=target_sr)
        chroma_sum = np.sum(chroma, axis=1).astype(np.float64)
        if float(np.sum(chroma_sum)) > 1e-6:
            best_corr = -1.0
            best_key = None
            for shift in range(12):
                rolled = np.roll(chroma_sum, -shift)
                corr_maj = _pearson_corr(rolled, _MAJOR_PROFILE)
                if corr_maj > best_corr:
                    best_corr = corr_maj
                    best_key = f"{_PITCH_CLASSES[shift]} major"
                corr_min = _pearson_corr(rolled, _MINOR_PROFILE)
                if corr_min > best_corr:
                    best_corr = corr_min
                    best_key = f"{_PITCH_CLASSES[shift]} minor"

            # Normalize correlation [-1, 1] -> [0, 1] focused on positive correlation
            norm_conf = round(max(0.0, min(1.0, best_corr)), 3)
            if norm_conf >= 0.25 and best_key is not None:
                key_val = best_key
                key_conf = norm_conf
    except Exception:
        key_val = None
        key_conf = None

    return MusicalAnalysisResult(
        bpm=bpm_val,
        bpm_confidence=bpm_conf,
        musical_key=key_val,
        key_confidence=key_conf,
    )
