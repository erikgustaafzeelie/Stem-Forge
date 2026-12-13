# StemForge

**StemForge** is a production-grade web application for separating uploaded music into **6 downloadable WAV stems** (`vocals`, `backing_vocals`, `bass_guitar`, `drums`, `guitar`, `synth`) and generating a **Standard MIDI File (`.mid`)** for each stem, complete with a browser-based dark-studio DAW player.

---

## Architecture

- **Frontend (`frontend/`)**: React 19, TypeScript (strict), Vite, Tailwind CSS v4 (`@tailwindcss/vite`), TanStack Query v5, WaveSurfer.js v7 (rendered from pre-computed server-side peaks), `@tonejs/midi` Piano Roll + Web Audio synth auditioning, and a synchronized HTML5 `<audio>` + Web Audio API multi-track mixer (`AudioContext.createMediaElementSource` -> per-stem `GainNode` -> master `GainNode`).
- **Backend (`backend/`)**: Python 3.11, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0, Alembic, PostgreSQL 16, Celery 5 + Redis 7 (task queue + Celery Beat 24h TTL reaper + Redis Streams `XADD`/`XREAD` for SSE progress with `Last-Event-ID` replay).
- **Audio ML & DSP Pipeline**:
  1. **Validation & Canonicalization**: `ffprobe` / `ffmpeg` (`shell=False`) enforcing `.mp3`, `.wav`, `.flac`, `.m4a`, max 200 MB, max 15 minutes, converting to canonical `44.1 kHz` stereo WAV.
  2. **Musical Analysis**: `librosa.beat.beat_track` for BPM and `chroma_cqt` + Krumhansl-Schmuckler tonal profiles for musical key with normalized confidence scores (`null` if confidence `< 0.25`).
  3. **Primary Separation**: Demucs `htdemucs_6s` (`vocals`, `drums`, `bass`, `guitar`, `piano`, `other`).
  4. **Backing Vocal Separation**: `audio-separator` with a UVR Karaoke/BVE model (`UVR_MDXNET_KARA_2.onnx` by default, configurable via `BACKING_VOCAL_MODEL`). Explicitly maps `"Vocals"` -> `vocals.wav` (lead) and `"Instrumental"` -> `backing_vocals.wav`.
  5. **Synth Assembly**: Sample-aligned float32 summation (`synth = piano + other`) with safety peak limiting only if `|sample| > 1.0`. All 6 final stems are aligned to identical sample rate (`44100 Hz`), channel count (`2`), and frame length.
  6. **MIDI Transcription**: `basic-pitch` (ONNX Runtime backend) for pitched stems; `OnsetDrumMidiProvider` (explicitly marked `experimental`) for drums. Always emits a valid `.mid` file even when 0 notes are detected.
  7. **Waveform Peaks & ZIP Bundle**: Pre-computed ~2,000-bucket min/max JSON peaks per stem + `stemforge_{job_id}.zip` (`ZIP_STORED` for WAVs, `ZIP_DEFLATED` for MIDIs + `manifest.json`).

---

## Quick Start (Docker Compose)

### CPU-First Default (Works on any machine)

```bash
cp .env.example .env
docker compose -f infra/docker-compose.yml up --build
```

Open **http://localhost:8080** in your browser. API docs are available at **http://localhost:8000/api/docs**.

### NVIDIA GPU Acceleration

```bash
docker compose -f infra/docker-compose.yml -f infra/docker-compose.gpu.yml up --build
```

### Instant Local UI Development (`AUDIO_PIPELINE_MODE=mock`)

To test the entire full-stack workflow in seconds without downloading ~5 GB of ML weights:

```bash
AUDIO_PIPELINE_MODE=mock docker compose -f infra/docker-compose.yml up --build
```

In `mock` mode, deterministic musical sine/chord stems and valid Standard MIDI files are synthesized while still running real `ffmpeg`, `librosa` analysis, waveform peak extraction, HTTP Range streaming, Redis Streams SSE, and ZIP bundling.

---

## Model Cache Warming

Model weights are persisted in the `stemforge_models` Docker volume (`/models` -> `TORCH_HOME` and `AUDIO_SEPARATOR_MODEL_DIR`). On the first real job, Demucs (`htdemucs_6s`) and `audio-separator` (`UVR_MDXNET_KARA_2.onnx`) will download their weights into `/models`. Subsequent jobs reuse the cached weights immediately.

---

## Development & Testing

### Backend (`uv` + `pytest`)

```bash
cd backend
uv sync --extra dev
uv run python scripts/export_openapi.py
uv run pytest -v
```

### Frontend (`pnpm` + `vitest` + `openapi-typescript`)

```bash
cd frontend
pnpm install
pnpm generate:types
pnpm test
pnpm build
```

---

## Third-Party Model Licenses & Known Limitations

- **Demucs (`htdemucs_6s`)**: MIT License (Meta Research).
- **UVR MDX-Net / BVE Models (`audio-separator`)**: MIT License (Ultimate Vocal Remover / python-audio-separator).
- **Basic Pitch**: Apache 2.0 License (Spotify).
- **Known Limitations**:
  - AI stem separation is best-effort and may introduce phase artifacts or bleed between acoustically similar instruments.
  - The `synth` stem is a composite of Demucs `piano` + `other` and may contain non-synth instruments (strings, brass, pads, FX) present in the mix.
  - Audio-to-MIDI transcription is approximate; drum MIDI uses experimental onset + spectral centroid classification (Kick / Snare / Hi-Hat) and is explicitly badged as `Experimental` in the UI and manifest.
  - Uploaded files and generated artifacts are retained for **24 hours** by default (`JOB_TTL_HOURS=24`) and automatically purged by Celery Beat.
