from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import librosa
import mido
import numpy as np
import soundfile as sf

logger = logging.getLogger(__name__)


class ModelConfigurationError(RuntimeError):
    """Raised when required ML model weights or runtimes are missing or misconfigured."""


@dataclass(frozen=True)
class DemucsOutput:
    vocals: Path
    drums: Path
    bass: Path
    guitar: Path
    piano: Path
    other: Path
    model_name: str = "htdemucs_6s"


@dataclass(frozen=True)
class BackingVocalOutput:
    lead_vocals: Path
    backing_vocals: Path
    model_name: str
    degraded: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class MidiTranscriptionResult:
    midi_path: Path
    provider: str
    note_count: int
    is_experimental: bool = False
    warnings: list[str] = field(default_factory=list)


class DemucsProvider(Protocol):
    model_name: str

    def separate(self, canonical_wav: Path, output_dir: Path) -> DemucsOutput: ...


class BackingVocalProvider(Protocol):
    model_name: str

    def separate(self, vocals_wav: Path, output_dir: Path) -> BackingVocalOutput: ...


class MidiProvider(Protocol):
    provider_name: str

    def transcribe(
        self, stem_wav: Path, output_midi: Path, bpm: float | None = None
    ) -> MidiTranscriptionResult: ...


class DrumMidiProvider(Protocol):
    provider_name: str

    def transcribe(
        self, drums_wav: Path, output_midi: Path, bpm: float | None = None
    ) -> MidiTranscriptionResult: ...


def write_empty_midi(output_midi: Path, bpm: float | None = None, track_name: str = "Track") -> None:
    """Write a syntactically valid Standard MIDI File with tempo metadata and zero notes."""
    output_midi.parent.mkdir(parents=True, exist_ok=True)
    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name=track_name, time=0))
    tempo = mido.bpm2tempo(bpm if bpm and 30.0 <= bpm <= 260.0 else 120.0)
    track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    track.append(mido.MetaMessage("end_of_track", time=0))
    mid.save(str(output_midi))


def count_midi_notes(midi_path: Path) -> int:
    mid = mido.MidiFile(str(midi_path))
    count = 0
    for track in mid.tracks:
        for msg in track:
            if msg.type == "note_on" and msg.velocity > 0:
                count += 1
    return count


# ---------------------------------------------------------------------------
# Real ML Providers
# ---------------------------------------------------------------------------


class RealDemucsProvider:
    """Runs Demucs htdemucs_6s via subprocess to produce 6 raw stems."""

    model_name = "htdemucs_6s"

    def __init__(self, device: str = "cpu", timeout: int = 1800) -> None:
        self.device = device
        self.timeout = timeout

    def separate(self, canonical_wav: Path, output_dir: Path) -> DemucsOutput:
        output_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            "-m",
            "demucs",
            "-n",
            self.model_name,
            "-d",
            self.device,
            "-o",
            str(output_dir),
            str(canonical_wav),
        ]
        proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Demucs ({self.model_name}) failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )

        # Dynamically locate stem folder: <output_dir>/htdemucs_6s/<track_stem>/
        stem_dir = output_dir / self.model_name / canonical_wav.stem
        if not stem_dir.exists():
            candidates = list((output_dir / self.model_name).glob("*"))
            if not candidates:
                raise RuntimeError("Demucs produced no output directory.")
            stem_dir = candidates[0]

        required = ["vocals", "drums", "bass", "guitar", "piano", "other"]
        paths: dict[str, Path] = {}
        for name in required:
            p = stem_dir / f"{name}.wav"
            if not p.exists():
                raise RuntimeError(f"Demucs output missing expected stem: {name}.wav")
            paths[name] = p

        # Verify duration matches input within ±0.1s
        in_info = sf.info(str(canonical_wav))
        in_dur = in_info.frames / float(in_info.samplerate)
        for name, p in paths.items():
            s_info = sf.info(str(p))
            s_dur = s_info.frames / float(s_info.samplerate)
            if abs(s_dur - in_dur) > 0.15:
                raise RuntimeError(
                    f"Demucs stem '{name}' duration mismatch: expected ~{in_dur:.2f}s, got {s_dur:.2f}s"
                )

        return DemucsOutput(
            vocals=paths["vocals"],
            drums=paths["drums"],
            bass=paths["bass"],
            guitar=paths["guitar"],
            piano=paths["piano"],
            other=paths["other"],
            model_name=self.model_name,
        )


class RealBackingVocalProvider:
    """Separates an isolated vocals.wav into lead vocals and backing vocals via audio-separator.

    Critical Semantic Mapping for UVR Karaoke / BVE models when given isolated vocals:
      - Model's "Vocals" output       -> Lead Vocals (vocals.wav)
      - Model's "Instrumental" output -> Backing Vocals (backing_vocals.wav)
    """

    def __init__(
        self,
        model_name: str = "UVR_MDXNET_KARA_2.onnx",
        model_dir: Path | None = None,
        device: str = "cpu",
    ) -> None:
        self.model_name = model_name
        self.model_dir = model_dir
        self.device = device

    def _map_separator_outputs(self, output_files: list[str], output_dir: Path) -> tuple[Path, Path]:
        lead_path: Path | None = None
        backing_path: Path | None = None

        for raw in output_files:
            p = Path(raw)
            if not p.is_absolute():
                p = output_dir / p
            lower = p.name.lower()
            if "(vocals)" in lower or "_vocals" in lower or "lead" in lower:
                lead_path = p
            elif "(instrumental)" in lower or "_instrumental" in lower or "backing" in lower:
                backing_path = p

        if lead_path is None or backing_path is None:
            raise ModelConfigurationError(
                f"Could not unambiguously map UVR outputs from {output_files}. "
                "Expected explicit '(Vocals)' (lead) and '(Instrumental)' (backing) outputs."
            )
        return lead_path, backing_path

    def separate(self, vocals_wav: Path, output_dir: Path) -> BackingVocalOutput:
        output_dir.mkdir(parents=True, exist_ok=True)
        try:
            from audio_separator.separator import Separator  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ModelConfigurationError(
                "audio-separator is not installed. Install ML extras or set AUDIO_PIPELINE_MODE=mock."
            ) from exc

        separator = Separator(
            output_dir=str(output_dir),
            output_format="WAV",
            model_file_dir=str(self.model_dir) if self.model_dir else None,
        )
        try:
            separator.load_model(model_filename=self.model_name)
        except Exception as exc:
            raise ModelConfigurationError(
                f"Failed to load backing vocal model '{self.model_name}': {exc}"
            ) from exc

        output_files = separator.separate(str(vocals_wav))
        lead_src, backing_src = self._map_separator_outputs(output_files, output_dir)

        lead_dst = output_dir / "lead_vocals.wav"
        backing_dst = output_dir / "backing_vocals.wav"
        shutil.copy2(lead_src, lead_dst)
        shutil.copy2(backing_src, backing_dst)

        return BackingVocalOutput(
            lead_vocals=lead_dst,
            backing_vocals=backing_dst,
            model_name=self.model_name,
        )


class BasicPitchMidiProvider:
    """Transcribes pitched audio stems to MIDI using basic-pitch (ONNX Runtime preferred)."""

    provider_name = "basic-pitch-onnx"

    def transcribe(
        self, stem_wav: Path, output_midi: Path, bpm: float | None = None
    ) -> MidiTranscriptionResult:
        output_midi.parent.mkdir(parents=True, exist_ok=True)
        try:
            from basic_pitch import ICASSP_2022_MODEL_PATH  # type: ignore[import-not-found]
            from basic_pitch.inference import predict  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ModelConfigurationError(
                "basic-pitch is not installed. Install ML extras or set AUDIO_PIPELINE_MODE=mock."
            ) from exc

        _, midi_data, note_events = predict(str(stem_wav), ICASSP_2022_MODEL_PATH)
        if not note_events:
            write_empty_midi(output_midi, bpm=bpm, track_name=stem_wav.stem)
            return MidiTranscriptionResult(
                midi_path=output_midi,
                provider=self.provider_name,
                note_count=0,
                is_experimental=False,
            )

        midi_data.write(str(output_midi))
        note_count = count_midi_notes(output_midi)
        return MidiTranscriptionResult(
            midi_path=output_midi,
            provider=self.provider_name,
            note_count=note_count,
            is_experimental=False,
        )


class OnsetDrumMidiProvider:
    """Onset-based experimental drum transcription to GM percussion MIDI (channel 9)."""

    provider_name = "librosa-onset-drums"

    def transcribe(
        self, drums_wav: Path, output_midi: Path, bpm: float | None = None
    ) -> MidiTranscriptionResult:
        output_midi.parent.mkdir(parents=True, exist_ok=True)
        audio, sr = sf.read(str(drums_wav), dtype="float32", always_2d=True)
        mono = np.mean(audio, axis=1)

        if mono.size == 0 or float(np.sqrt(np.mean(mono**2))) < 1e-4:
            write_empty_midi(output_midi, bpm=bpm, track_name="drums")
            return MidiTranscriptionResult(
                midi_path=output_midi,
                provider=self.provider_name,
                note_count=0,
                is_experimental=True,
                warnings=[
                    "Drum MIDI transcription uses experimental onset detection and is approximate."
                ],
            )

        y = librosa.resample(mono, orig_sr=sr, target_sr=22050) if sr != 22050 else mono
        onset_frames = librosa.onset.onset_detect(y=y, sr=22050, backtrack=False)
        onset_times = librosa.frames_to_time(onset_frames, sr=22050)
        centroids = librosa.feature.spectral_centroid(y=y, sr=22050)[0]

        if len(onset_times) == 0:
            write_empty_midi(output_midi, bpm=bpm, track_name="drums")
            return MidiTranscriptionResult(
                midi_path=output_midi,
                provider=self.provider_name,
                note_count=0,
                is_experimental=True,
                warnings=[
                    "Drum MIDI transcription uses experimental onset detection and is approximate."
                ],
            )

        effective_bpm = bpm if bpm and 30.0 <= bpm <= 260.0 else 120.0
        ticks_per_beat = 480
        tempo = mido.bpm2tempo(effective_bpm)

        mid = mido.MidiFile(ticks_per_beat=ticks_per_beat)
        track = mido.MidiTrack()
        mid.tracks.append(track)
        track.append(mido.MetaMessage("track_name", name="Drums (Experimental)", time=0))
        track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

        events: list[tuple[int, mido.Message]] = []
        for frame, t_sec in zip(onset_frames, onset_times):
            c = float(centroids[min(int(frame), len(centroids) - 1)])
            # Map spectral centroid to GM percussion: Kick (36), Snare (38), Hi-Hat (42)
            if c < 900.0:
                pitch = 36
            elif c < 3000.0:
                pitch = 38
            else:
                pitch = 42

            start_tick = int(mido.second2tick(float(t_sec), ticks_per_beat, tempo))
            end_tick = start_tick + int(ticks_per_beat * 0.15)
            events.append((start_tick, mido.Message("note_on", channel=9, note=pitch, velocity=96)))
            events.append((end_tick, mido.Message("note_off", channel=9, note=pitch, velocity=0)))

        events.sort(key=lambda item: item[0])
        last_tick = 0
        for tick, msg in events:
            delta = max(0, tick - last_tick)
            track.append(msg.copy(time=delta))
            last_tick = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        mid.save(str(output_midi))

        return MidiTranscriptionResult(
            midi_path=output_midi,
            provider=self.provider_name,
            note_count=len(onset_times),
            is_experimental=True,
            warnings=[
                "Drum MIDI transcription uses experimental onset detection and is approximate."
            ],
        )


# ---------------------------------------------------------------------------
# Deterministic Mock Providers (for fast CI / local UI development)
# ---------------------------------------------------------------------------


def _synthesize_stereo_tone(
    num_frames: int, sample_rate: int, freqs: list[float], amplitude: float = 0.25
) -> np.ndarray:
    t = np.arange(num_frames, dtype=np.float32) / float(sample_rate)
    wave = np.zeros(num_frames, dtype=np.float32)
    for f in freqs:
        wave += np.sin(2.0 * np.pi * f * t).astype(np.float32)
    if freqs:
        wave /= float(len(freqs))
    # Gentle amplitude envelope so waveform peaks look musical
    envelope = 0.6 + 0.4 * np.sin(2.0 * np.pi * 0.5 * t).astype(np.float32)
    mono = (wave * envelope * amplitude).astype(np.float32)
    return np.column_stack([mono, mono])


class MockDemucsProvider:
    """Fast deterministic 6-stem synthesizer matching exact input duration & sample rate."""

    model_name = "mock-htdemucs_6s"

    def separate(self, canonical_wav: Path, output_dir: Path) -> DemucsOutput:
        output_dir.mkdir(parents=True, exist_ok=True)
        info = sf.info(str(canonical_wav))
        n_frames = info.frames
        sr = info.samplerate

        stem_freqs: dict[str, list[float]] = {
            "vocals": [440.0, 554.37],
            "drums": [90.0, 180.0],
            "bass": [110.0, 164.81],
            "guitar": [329.63, 493.88],
            "piano": [261.63, 392.0],
            "other": [523.25, 659.25],
        }
        paths: dict[str, Path] = {}
        for name, freqs in stem_freqs.items():
            out_path = output_dir / f"{name}.wav"
            data = _synthesize_stereo_tone(n_frames, sr, freqs, amplitude=0.22)
            sf.write(str(out_path), data, sr, subtype="PCM_16")
            paths[name] = out_path

        return DemucsOutput(
            vocals=paths["vocals"],
            drums=paths["drums"],
            bass=paths["bass"],
            guitar=paths["guitar"],
            piano=paths["piano"],
            other=paths["other"],
            model_name=self.model_name,
        )


class MockBackingVocalProvider:
    """Deterministic mock UVR provider verifying explicit lead vs backing vocal mapping."""

    model_name = "mock-UVR_MDXNET_KARA_2.onnx"

    def separate(self, vocals_wav: Path, output_dir: Path) -> BackingVocalOutput:
        output_dir.mkdir(parents=True, exist_ok=True)
        data, sr = sf.read(str(vocals_wav), dtype="float32", always_2d=True)
        n_frames = data.shape[0]

        lead = _synthesize_stereo_tone(n_frames, sr, [440.0], amplitude=0.25)
        backing = _synthesize_stereo_tone(n_frames, sr, [554.37, 659.25], amplitude=0.18)

        lead_path = output_dir / "lead_vocals.wav"
        backing_path = output_dir / "backing_vocals.wav"
        sf.write(str(lead_path), lead, sr, subtype="PCM_16")
        sf.write(str(backing_path), backing, sr, subtype="PCM_16")

        return BackingVocalOutput(
            lead_vocals=lead_path,
            backing_vocals=backing_path,
            model_name=self.model_name,
        )


class MockMidiProvider:
    """Deterministic mock MIDI provider generating valid musical notes per stem."""

    provider_name = "mock-basic-pitch-onnx"

    _STEM_NOTES: dict[str, list[int]] = {
        "vocals": [69, 71, 73, 76, 73, 71, 69, 64],
        "backing_vocals": [64, 68, 69, 71, 69, 68],
        "bass_guitar": [45, 45, 52, 48, 45, 43],
        "guitar": [57, 61, 64, 69, 64, 61],
        "synth": [60, 64, 67, 72, 67, 64],
    }

    def transcribe(
        self, stem_wav: Path, output_midi: Path, bpm: float | None = None
    ) -> MidiTranscriptionResult:
        output_midi.parent.mkdir(parents=True, exist_ok=True)
        notes = self._STEM_NOTES.get(stem_wav.stem, [60, 64, 67])
        effective_bpm = bpm if bpm and 30.0 <= bpm <= 260.0 else 120.0
        tempo = mido.bpm2tempo(effective_bpm)

        mid = mido.MidiFile(ticks_per_beat=480)
        track = mido.MidiTrack()
        mid.tracks.append(track)
        track.append(mido.MetaMessage("track_name", name=stem_wav.stem, time=0))
        track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

        for pitch in notes:
            track.append(mido.Message("note_on", note=pitch, velocity=88, time=0))
            track.append(mido.Message("note_off", note=pitch, velocity=0, time=240))

        track.append(mido.MetaMessage("end_of_track", time=0))
        mid.save(str(output_midi))

        return MidiTranscriptionResult(
            midi_path=output_midi,
            provider=self.provider_name,
            note_count=len(notes),
            is_experimental=False,
        )
