from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any


def build_job_bundle(
    bundle_path: Path,
    stems_dir: Path,
    midi_dir: Path,
    manifest: dict[str, Any],
) -> Path:
    """Create a ZIP bundle with ZIP_STORED WAVs, ZIP_DEFLATED MIDIs, and manifest.json."""
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = bundle_path.with_suffix(".zip.tmp")

    with zipfile.ZipFile(tmp_path, mode="w") as zf:
        for wav in sorted(stems_dir.glob("*.wav")):
            zf.write(wav, arcname=f"stems/{wav.name}", compress_type=zipfile.ZIP_STORED)

        for mid in sorted(midi_dir.glob("*.mid")):
            zf.write(mid, arcname=f"midi/{mid.name}", compress_type=zipfile.ZIP_DEFLATED)

        zf.writestr(
            "manifest.json",
            json.dumps(manifest, indent=2, sort_keys=True),
            compress_type=zipfile.ZIP_DEFLATED,
        )

    tmp_path.replace(bundle_path)
    return bundle_path
