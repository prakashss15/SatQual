"""JSON-safe conversion of NumPy / pandas objects and UTC timestamp handling."""
from __future__ import annotations

import datetime as dt
import math
from typing import Any

import numpy as np


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def iso_utc(value: dt.datetime | None) -> str | None:
    """Serialise naive-UTC or aware datetimes as ISO-8601 with a trailing 'Z'."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return value.isoformat(timespec="milliseconds") + "Z"


def jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return jsonable(obj.tolist())
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(obj, dt.datetime):
        return iso_utc(obj)
    if hasattr(obj, "isoformat") and hasattr(obj, "to_pydatetime"):  # pandas Timestamp
        return iso_utc(obj.to_pydatetime())
    return obj


def downsample_indices(n: int, max_points: int) -> np.ndarray:
    """Uniform index selection for plotting; full-resolution data stays in the archive/exports."""
    if n <= max_points:
        return np.arange(n)
    return np.unique(np.linspace(0, n - 1, max_points).round().astype(int))


def minmax_downsample(y: np.ndarray, max_points: int) -> np.ndarray:
    """Bucketed min/max index selection that preserves peaks (used for vibration traces)."""
    n = len(y)
    if n <= max_points:
        return np.arange(n)
    buckets = max(1, max_points // 2)
    edges = np.linspace(0, n, buckets + 1).astype(int)
    idx = []
    for a, b in zip(edges[:-1], edges[1:]):
        if b <= a:
            continue
        seg = y[a:b]
        i1, i2 = a + int(np.nanargmin(seg)), a + int(np.nanargmax(seg))
        idx.extend(sorted({i1, i2}))
    return np.array(idx, dtype=int)
