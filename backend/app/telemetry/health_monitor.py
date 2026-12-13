"""Transparent satellite health aggregation (NORMAL / WARNING / CRITICAL / UNKNOWN).

Per sensor and sample:  CRITICAL if threshold state 2;  WARNING if state 1 or stuck;  UNKNOWN if missing/invalid.
Per sample (overall), evaluated in this order:
  1. CRITICAL  if ANY sensor is CRITICAL (a valid critical excursion is never hidden by other normal sensors)
  2. WARNING   if ANY sensor is WARNING
  3. UNKNOWN   if >= unknown_fraction of sensors are missing, or ANY essential sensor is missing
  4. NORMAL    otherwise
Phase-level functional status: CRITICAL if any CRITICAL sample; WARNING if any WARNING sample; UNKNOWN if there are
no samples or > 5 % UNKNOWN samples; NORMAL otherwise. Statistical and Isolation-Forest flags are ADVISORY and do
not change the health state (they are reported as anomaly events).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.telemetry import SENSORS

STATES = ["NORMAL", "WARNING", "CRITICAL", "UNKNOWN"]


def classify(thr: dict, missing_cfg: dict) -> dict:
    st = thr["states"][SENSORS].to_numpy()
    stuck = thr["stuck"][SENSORS].to_numpy()
    miss = thr["missing"][SENSORS].to_numpy()
    frac = float(missing_cfg.get("unknown_if_missing_fraction_ge", 0.3))
    essential = [SENSORS.index(s) for s in missing_cfg.get("essential_sensors", [])]
    crit = (st >= 2).any(axis=1)
    warn = ((st == 1) | stuck).any(axis=1)
    unk = (miss.mean(axis=1) >= frac) | (miss[:, essential].any(axis=1) if essential else False)
    overall = np.select([crit, warn, unk], ["CRITICAL", "WARNING", "UNKNOWN"], default="NORMAL")
    reasons = []
    for k in range(len(overall)):
        if overall[k] == "NORMAL":
            reasons.append("")
            continue
        r = [f"{SENSORS[j]}:{'CRIT' if st[k, j] >= 2 else 'WARN' if st[k, j] == 1 else 'STUCK' if stuck[k, j] else 'MISSING'}"
             for j in range(len(SENSORS)) if st[k, j] > 0 or stuck[k, j] or miss[k, j]]
        reasons.append(",".join(r))
    per_sensor = pd.DataFrame(np.where(st >= 2, "CRITICAL", np.where((st == 1) | stuck, "WARNING",
                                                                    np.where(miss, "UNKNOWN", "NORMAL"))), columns=SENSORS)
    return {"overall": overall, "reasons": reasons, "per_sensor": per_sensor}


def functional_status(overall: np.ndarray, unknown_fraction: float = 0.05) -> dict:
    n = len(overall)
    counts = {s: int(np.sum(overall == s)) for s in STATES}
    if n == 0:
        status = "UNKNOWN"
    elif counts["CRITICAL"]:
        status = "CRITICAL"
    elif counts["WARNING"]:
        status = "WARNING"
    elif counts["UNKNOWN"] / n > unknown_fraction:
        status = "UNKNOWN"
    else:
        status = "NORMAL"
    return {"status": status, "samples": n, "counts": counts,
            "fractions": {s: (c / n if n else None) for s, c in counts.items()},
            "rule": "CRITICAL > WARNING > UNKNOWN (>5 % unknown or no data) > NORMAL"}
