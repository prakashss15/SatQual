"""Telemetry preprocessing. Raw data is NEVER modified: every step works on copies and is logged.

Steps: timestamp validation -> sorting -> duplicate removal -> invalid-value detection (non-numeric, +/-inf,
       outside the sensor plausibility range) -> short-gap linear interpolation (<= max gap) -> trailing filters
       (moving average, median) -> trailing rolling mean / std / min / max / RMS -> per-sample quality flags.
Threshold detection later uses the VALID RAW values (not the filtered ones), so filtering cannot hide excursions.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.telemetry import SENSORS

Q_OK, Q_INTERP, Q_MISSING, Q_INVALID = "OK", "INTERPOLATED", "MISSING", "INVALID"


def plausibility_range(lim: dict) -> tuple[float, float]:
    """Values beyond critical limits +/- 2x the critical span are treated as physically implausible (sensor error)."""
    span = lim["critical_max"] - lim["critical_min"]
    return lim["critical_min"] - 2 * span, lim["critical_max"] + 2 * span


def _runs(mask: np.ndarray):
    edges = np.diff(np.r_[0, mask.astype(np.int8), 0])
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))


def preprocess(raw: pd.DataFrame, limits: dict, settings: dict) -> dict:
    log: list[dict] = []
    df = raw.copy()
    n_in = len(df)
    ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    bad_ts = int(ts.isna().sum())
    if bad_ts:
        log.append({"step": "timestamp_validation", "action": "removed", "count": bad_ts,
                    "detail": "rows with unparseable timestamps"})
    df["timestamp"] = ts
    df = df[ts.notna()]
    was_sorted = bool(df["timestamp"].is_monotonic_increasing)
    df = df.sort_values("timestamp", kind="stable")
    if not was_sorted:
        log.append({"step": "sorting", "action": "reordered", "count": int(len(df)), "detail": "sorted by timestamp"})
    dup = df["timestamp"].duplicated(keep="first")
    if dup.any():
        log.append({"step": "duplicate_detection", "action": "removed", "count": int(dup.sum()),
                    "detail": "duplicate timestamps; first occurrence kept"})
    df = df[~dup].reset_index(drop=True)
    if "sample_index" not in df:
        df["sample_index"] = np.arange(len(df))

    max_gap = int(settings.get("max_interpolation_gap_samples", 5))
    valid = pd.DataFrame(index=df.index)
    clean = pd.DataFrame(index=df.index)
    quality = pd.DataFrame(Q_OK, index=df.index, columns=SENSORS)
    for s in SENSORS:
        x = pd.to_numeric(df[s], errors="coerce") if s in df else pd.Series(np.nan, index=df.index)
        x = x.replace([np.inf, -np.inf], np.nan)
        lo, hi = plausibility_range(limits[s])
        implausible = (x < lo) | (x > hi)
        missing = x.isna()
        nonnum = missing & df[s].notna() if s in df else missing & False
        n_inv = int(implausible.sum() + nonnum.sum())
        if n_inv:
            log.append({"step": "invalid_value_detection", "sensor": s, "action": "set_missing", "count": n_inv,
                        "detail": f"non-numeric or outside plausibility range [{lo:g}, {hi:g}]"})
        quality.loc[implausible | nonnum, s] = Q_INVALID
        quality.loc[missing & ~nonnum, s] = Q_MISSING
        x = x.mask(implausible)
        valid[s] = x
        filled = x.copy()
        n_interp = 0
        for a, b in _runs(x.isna().to_numpy()):
            if b - a <= max_gap and a > 0 and b < len(x):
                filled.iloc[a:b] = np.interp(np.arange(a, b), [a - 1, b], [x.iloc[a - 1], x.iloc[b]])
                quality.iloc[a:b, quality.columns.get_loc(s)] = Q_INTERP
                n_interp += b - a
        if n_interp:
            log.append({"step": "interpolation", "sensor": s, "action": "linear_interpolation", "count": n_interp,
                        "detail": f"gaps of <= {max_gap} samples filled; longer gaps left missing"})
        n_left = int(filled.isna().sum())
        if n_left:
            log.append({"step": "missing_values", "sensor": s, "action": "left_missing", "count": n_left,
                        "detail": "gap longer than interpolation limit or at series edge"})
        clean[s] = filled

    ma_w = int(settings.get("moving_average_window", 5))
    md_w = int(settings.get("median_window", 5))
    rw = int(settings.get("rolling_window", 60))
    feats = {}
    for s in SENSORS:
        x = clean[s]
        feats[f"{s}__ma"] = x.rolling(ma_w, min_periods=1).mean()
        feats[f"{s}__median"] = x.rolling(md_w, min_periods=1).median()
        r = x.rolling(rw, min_periods=2)
        feats[f"{s}__roll_mean"] = r.mean()
        feats[f"{s}__roll_std"] = r.std()
        feats[f"{s}__roll_min"] = r.min()
        feats[f"{s}__roll_max"] = r.max()
        feats[f"{s}__roll_rms"] = np.sqrt((x ** 2).rolling(rw, min_periods=2).mean())
    feats = pd.DataFrame(feats)

    stats = {}
    for s in SENSORS:
        v = valid[s]
        stats[s] = {"count": int(v.notna().sum()), "missing": int(v.isna().sum()),
                    "interpolated": int((quality[s] == Q_INTERP).sum()),
                    "min": _f(v.min()), "max": _f(v.max()), "mean": _f(v.mean()), "std": _f(v.std()),
                    "rms": _f(np.sqrt(np.nanmean(v.to_numpy() ** 2))) if v.notna().any() else None,
                    "unit": limits[s]["unit"]}
    meta = df[[c for c in ("sample_index", "timestamp", "scenario", "phase") if c in df]].copy()
    return {"meta": meta, "valid": valid, "clean": clean, "features": feats, "quality": quality,
            "stats": stats, "log": log, "rows_in": n_in, "rows_out": int(len(df))}


def _f(v):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else float(v)
