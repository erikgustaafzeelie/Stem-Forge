from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.api.v1.jobs import _get_job_or_404, get_storage_dep
from app.core.exceptions import NotFoundError, ValidationError
from app.db.models import JobStatus, STEM_METADATA, StemName
from app.db.session import get_db
from app.schemas.stems import StemInfoResponse, WaveformPeaksResponse
from app.services.storage.local import LocalStorageBackend

router = APIRouter(prefix="/api/v1/jobs/{job_id}/stems", tags=["stems"])

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
_CHUNK_SIZE = 64 * 1024


def _iter_file_range(path: Path, start: int, end: int) -> Iterator[bytes]:
    with path.open("rb") as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = f.read(min(_CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


@router.get("", response_model=list[StemInfoResponse])
def list_stems(
    job_id: str,
    db: Session = Depends(get_db),
) -> list[StemInfoResponse]:
    job = _get_job_or_404(db, job_id)
    if job.status != JobStatus.COMPLETE:
        raise ValidationError("Stems are not ready until job completes.", code="job_not_complete")

    by_name = {art.stem_name: art for art in job.stems}
    ordered = [
        StemName.VOCALS,
        StemName.BACKING_VOCALS,
        StemName.BASS_GUITAR,
        StemName.DRUMS,
        StemName.GUITAR,
        StemName.SYNTH,
    ]
    results: list[StemInfoResponse] = []
    for s in ordered:
        art = by_name.get(s)
        meta = STEM_METADATA[s]
        base_url = f"/api/v1/jobs/{job_id}/stems/{s.value}"
        results.append(
            StemInfoResponse(
                stem_name=s,
                label=meta["label"],
                color=meta["color"],
                status=art.status if art else "unavailable",
                wav_url=f"{base_url}/audio",
                midi_url=f"{base_url}/midi",
                waveform_url=f"{base_url}/waveform",
                file_size_bytes=art.file_size_bytes if art else 0,
                duration_seconds=art.duration_seconds if art else job.duration_seconds,
                midi_provider=art.midi_provider if art else None,
                midi_note_count=art.midi_note_count if art else 0,
                is_experimental=art.is_experimental if art else False,
                warnings=list(art.warnings or []) if art else [],
            )
        )
    return results


@router.get("/{stem_name}/waveform", response_model=WaveformPeaksResponse)
def get_stem_waveform(
    job_id: str,
    stem_name: StemName,
    db: Session = Depends(get_db),
    storage: LocalStorageBackend = Depends(get_storage_dep),
) -> WaveformPeaksResponse:
    _get_job_or_404(db, job_id)
    wf_path = storage.waveform_path(job_id, stem_name.value)
    if not wf_path.exists():
        raise NotFoundError(f"Waveform peaks for stem '{stem_name.value}' not found.")
    data = json.loads(wf_path.read_text(encoding="utf-8"))
    return WaveformPeaksResponse(**data)


@router.get("/{stem_name}/audio")
def stream_stem_audio(
    job_id: str,
    stem_name: StemName,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
    db: Session = Depends(get_db),
    storage: LocalStorageBackend = Depends(get_storage_dep),
) -> Response:
    _get_job_or_404(db, job_id)
    wav_path = storage.stem_path(job_id, stem_name.value)
    if not wav_path.exists():
        raise NotFoundError(f"Audio stem '{stem_name.value}' not found.")

    file_size = wav_path.stat().st_size

    if not range_header:
        return StreamingResponse(
            _iter_file_range(wav_path, 0, file_size - 1),
            status_code=status.HTTP_200_OK,
            media_type="audio/wav",
            headers={
                "Accept-Ranges": "bytes",
                "Content-Length": str(file_size),
                "Content-Disposition": f'inline; filename="{stem_name.value}.wav"',
            },
        )

    match = _RANGE_RE.match(range_header.strip())
    if not match:
        return Response(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    start_s, end_s = match.group(1), match.group(2)
    if start_s == "" and end_s == "":
        return Response(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    if start_s == "":
        suffix = int(end_s)
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else file_size - 1

    if start >= file_size or end < start:
        return Response(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    end = min(end, file_size - 1)
    content_length = end - start + 1

    return StreamingResponse(
        _iter_file_range(wav_path, start, end),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type="audio/wav",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(content_length),
            "Content-Disposition": f'inline; filename="{stem_name.value}.wav"',
        },
    )


@router.get("/{stem_name}/midi")
def download_stem_midi(
    job_id: str,
    stem_name: StemName,
    db: Session = Depends(get_db),
    storage: LocalStorageBackend = Depends(get_storage_dep),
) -> FileResponse:
    _get_job_or_404(db, job_id)
    midi_path = storage.midi_path(job_id, stem_name.value)
    if not midi_path.exists():
        raise NotFoundError(f"MIDI file for stem '{stem_name.value}' not found.")

    return FileResponse(
        path=midi_path,
        media_type="audio/midi",
        filename=f"{stem_name.value}.mid",
    )
