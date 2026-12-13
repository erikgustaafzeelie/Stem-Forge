from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf


def compute_waveform_peaks(
    wav_path: Path,
    output_json_path: Path,
    num_buckets: int = 2000,
) -> dict[str, Any]:
    """Compute compact normalized min/max waveform peaks JSON for WaveSurfer v7.

    Produces ~2000 interleaved [min, max] amplitude buckets rounded to 4 decimals in [-1.0, 1.0].
    """
    audio, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    mono = np.mean(audio, axis=1)
    total_samples = len(mono)
    duration = float(total_samples) / float(sr) if sr > 0 else 0.0

    if total_samples == 0:
        peaks: list[float] = [0.0, 0.0]
    else:
        buckets = min(num_buckets, total_samples)
        indices = np.linspace(0, total_samples, buckets + 1, dtype=np.int64)
        peaks = []
        for i in range(buckets):
            start = int(indices[i])
            end = int(indices[i + 1])
            if end <= start:
                end = min(start + 1, total_samples)
            segment = mono[start:end]
            lo = float(np.clip(np.min(segment), -1.0, 1.0))
            hi = float(np.clip(np.max(segment), -1.0, 1.0))
            peaks.append(round(lo, 4))
            peaks.append(round(hi, 4))

    payload = {
        "duration": round(duration, 4),
        "sample_rate": int(sr),
        "peaks": peaks,
    }
    output_json_path.parent.mkdir(parents=True, exist_ok=True)
    output_json_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload
