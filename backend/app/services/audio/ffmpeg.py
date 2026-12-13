from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import soundfile as sf


@dataclass(frozen=True)
class AudioProbeResult:
    duration_seconds: float
    sample_rate: int
    channels: int
    codec_name: str | None = None


class AudioValidationError(ValueError):
    """Raised when an uploaded file is not valid audio or violates constraints."""


def is_ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _probe_with_ffprobe(path: Path, timeout: int = 30) -> AudioProbeResult:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_name,sample_rate,channels,duration:format=duration",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(
        cmd,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise AudioValidationError(
            f"Unable to probe audio file: {proc.stderr.strip() or 'corrupt or unsupported file'}"
        )

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AudioValidationError("ffprobe returned invalid metadata.") from exc

    streams = payload.get("streams") or []
    if not streams:
        raise AudioValidationError("File does not contain a valid audio stream.")

    stream = streams[0]
    fmt = payload.get("format") or {}
    raw_duration = stream.get("duration") or fmt.get("duration")
    if raw_duration is None:
        raise AudioValidationError("Could not determine audio duration.")

    duration = float(raw_duration)
    sample_rate = int(stream.get("sample_rate") or 0)
    channels = int(stream.get("channels") or 0)
    if duration <= 0 or sample_rate <= 0 or channels <= 0:
        raise AudioValidationError("Invalid audio stream parameters.")

    return AudioProbeResult(
        duration_seconds=duration,
        sample_rate=sample_rate,
        channels=channels,
        codec_name=stream.get("codec_name"),
    )


def _probe_with_ffmpeg_fallback(path: Path, timeout: int = 30) -> AudioProbeResult:
    """Fallback when ffprobe binary is unavailable (e.g., minimal container with ffmpeg only)."""
    # Try soundfile first for uncompressed/FLAC files
    try:
        info = sf.info(str(path))
        if info.frames > 0 and info.samplerate > 0 and info.channels > 0:
            return AudioProbeResult(
                duration_seconds=info.frames / float(info.samplerate),
                sample_rate=int(info.samplerate),
                channels=int(info.channels),
                codec_name=info.subtype,
            )
    except Exception:
        pass

    # Fall back to ffmpeg -i stderr inspection
    if not is_ffmpeg_available():
        raise AudioValidationError("Neither ffprobe nor ffmpeg is installed.")

    proc = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(path)],
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    stderr = proc.stderr
    audio_match = re.search(r"Stream #\d+:\d+.*Audio:\s*([^,\s]+).*?(\d+)\s*Hz,\s*([^,]+)", stderr)
    dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if not audio_match or not dur_match:
        raise AudioValidationError("File does not contain a valid audio stream.")

    hours, mins, secs = int(dur_match.group(1)), int(dur_match.group(2)), float(dur_match.group(3))
    duration = hours * 3600 + mins * 60 + secs
    sample_rate = int(audio_match.group(2))
    channel_str = audio_match.group(3).lower()
    channels = 1 if "mono" in channel_str else 2
    if duration <= 0 or sample_rate <= 0:
        raise AudioValidationError("Invalid audio stream parameters.")

    return AudioProbeResult(
        duration_seconds=duration,
        sample_rate=sample_rate,
        channels=channels,
        codec_name=audio_match.group(1),
    )


def probe_audio(path: Path, max_duration_seconds: int = 900) -> AudioProbeResult:
    """Validate that `path` contains a valid audio stream within duration limits."""
    if not path.exists() or path.stat().st_size == 0:
        raise AudioValidationError("Uploaded file is empty.")

    if shutil.which("ffprobe") is not None:
        result = _probe_with_ffprobe(path)
    else:
        result = _probe_with_ffmpeg_fallback(path)

    if result.duration_seconds > max_duration_seconds:
        raise AudioValidationError(
            f"Audio duration ({result.duration_seconds:.1f}s) exceeds maximum allowed "
            f"({max_duration_seconds}s)."
        )
    return result


def convert_to_canonical_wav(
    input_path: Path,
    output_path: Path,
    sample_rate: int = 44100,
    channels: int = 2,
    timeout: int = 300,
) -> Path:
    """Convert any supported audio file to canonical 44.1 kHz stereo 16-bit PCM WAV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(input_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        str(sample_rate),
        "-ac",
        str(channels),
        str(output_path),
    ]
    proc = subprocess.run(
        cmd,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0 or not output_path.exists():
        raise AudioValidationError(
            f"FFmpeg conversion failed: {proc.stderr.strip() or 'unknown error'}"
        )
    return output_path
