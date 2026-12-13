from __future__ import annotations

import re
from pathlib import Path

ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".mp3", ".wav", ".flac", ".m4a"})

_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9._ -]+")


def sanitize_filename(filename: str | None) -> str:
    """Return a safe display filename without path components or control chars."""
    if not filename:
        return "untitled.wav"
    base = Path(filename).name
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip(" .")
    return cleaned[:180] if cleaned else "untitled.wav"


def validate_extension(filename: str | None) -> str:
    """Return normalized lowercase extension or raise ValueError."""
    if not filename:
        raise ValueError("Missing filename.")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise ValueError(f"Unsupported file extension '{ext or '(none)'}'. Allowed: {allowed}")
    return ext


def ensure_within_directory(base_dir: Path, target_path: Path) -> Path:
    """Prevent path traversal outside base_dir."""
    resolved_base = base_dir.resolve()
    resolved_target = target_path.resolve()
    if resolved_base not in resolved_target.parents and resolved_target != resolved_base:
        raise ValueError("Path traversal detected.")
    return resolved_target
