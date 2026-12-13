"""Controlled local storage paths and checksums. Clients never supply file paths."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def safe_name(name: str) -> str:
    cleaned = _SAFE.sub("_", name).strip("._")
    if not cleaned:
        raise ValueError("empty file name")
    return cleaned[:120]


def contained(base: Path, candidate: Path) -> Path:
    """Resolve ``candidate`` and ensure it lies inside ``base`` (prevents path traversal)."""
    base_r = base.resolve()
    cand_r = candidate.resolve()
    if base_r != cand_r and base_r not in cand_r.parents:
        raise PermissionError(f"Path {cand_r} escapes controlled directory {base_r}")
    return cand_r


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
