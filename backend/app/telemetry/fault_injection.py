"""Configurable synthetic fault injection with ground-truth labels kept SEPARATE from the telemetry.

Each fault spec: {fault_type, sensor (optional, default per type), start_index, duration_samples,
                  severity: 'warning' | 'critical'}
Excursion targets are derived from the configured limits so the injected severity matches its label:
    warning  target = midpoint of (warning_max, critical_max)   (inside the warning band)
    critical target = critical_max + 25 % of (critical_max - warning_max)
Returned ground truth: one row per fault event plus a per-sample boolean mask (never used as a detector feature).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.telemetry import SENSORS
from app.telemetry.sensor_simulator import SimParams, add_measurement_noise, simulate

FAULT_TYPES = {
    "battery_overheating": "battery_temp", "obc_overheating": "obc_temp", "battery_undervoltage": "battery_voltage",
    "excessive_current": "battery_current", "abnormal_discharge": "battery_current", "sensor_drift": "payload_temp",
    "sensor_spike": "obc_temp", "missing_measurements": "battery_temp", "stuck_sensor": "payload_temp",
    "excessive_vibration": "accel_x", "multiple": None,
}
PHYSICAL = {"battery_overheating", "obc_overheating", "battery_undervoltage", "excessive_current", "abnormal_discharge"}
MULTIPLE_SET = ["battery_overheating", "excessive_vibration", "sensor_spike"]


def _target(lim: dict, severity: str, upper: bool = True) -> float:
    if upper:
        return (lim["warning_max"] + lim["critical_max"]) / 2 if severity == "warning" else \
            lim["critical_max"] + 0.25 * (lim["critical_max"] - lim["warning_max"])
    return (lim["warning_min"] + lim["critical_min"]) / 2 if severity == "warning" else \
        lim["critical_min"] - 0.25 * (lim["warning_min"] - lim["critical_min"])


def expand_faults(specs: list[dict], n: int) -> list[dict]:
    """Validate specs and expand 'multiple' into simultaneous, overlapping faults."""
    out = []
    for i, s in enumerate(specs or []):
        ft = s.get("fault_type")
        if ft not in FAULT_TYPES:
            raise ValueError(f"Unknown fault type '{ft}'. Allowed: {sorted(FAULT_TYPES)}")
        sev = s.get("severity", "critical")
        if sev not in ("warning", "critical"):
            raise ValueError("severity must be 'warning' or 'critical'")
        a = int(s.get("start_index", n // 2))
        d = int(s.get("duration_samples", max(1, n // 10)))
        if not (0 <= a < n) or d < 1:
            raise ValueError(f"Fault {ft}: start_index must be within [0, {n}) and duration >= 1")
        b = min(n, a + d)
        if ft == "multiple":
            for j, sub in enumerate(MULTIPLE_SET):
                off = j * max(1, d // 6)
                out.append({"fault_type": sub, "sensor_id": FAULT_TYPES[sub], "start_index": min(a + off, n - 1),
                            "end_index": b, "severity": sev, "group": f"multiple-{i+1}"})
            continue
        sensor = s.get("sensor") or FAULT_TYPES[ft]
        if sensor not in SENSORS:
            raise ValueError(f"Unknown sensor '{sensor}'")
        out.append({"fault_type": ft, "sensor_id": sensor, "start_index": a, "end_index": b, "severity": sev,
                    "group": None})
    for k, f in enumerate(out, start=1):
        f["fault_code"] = f"F{k:02d}-{f['fault_type']}"
    return out


def _physical_profiles(faults, truth_df, limits):
    """Attach the physical forcing profile for faults that change the TRUE state."""
    phys = []
    for f in faults:
        if f["fault_type"] not in PHYSICAL:
            continue
        a, b = f["start_index"], f["end_index"]
        m = b - a
        ramp = 1 - np.exp(-np.arange(m) / max(5.0, m / 6))
        sev = f["severity"]
        dt = (truth_df["timestamp"].iloc[1] - truth_df["timestamp"].iloc[0]).total_seconds() if len(truth_df) > 1 else 1.0
        if f["fault_type"] in ("battery_overheating", "obc_overheating"):
            # Step in equilibrium temperature sized so the first-order node reaches the target after 60 % of the
            # fault window:  dT(t) = step (1 - exp(-t/tau))  =>  step = need / (1 - exp(-0.6 m dt / tau))
            s = "battery_temp" if f["fault_type"] == "battery_overheating" else "obc_temp"
            tau = 1500.0 if s == "battery_temp" else 600.0
            need = _target(limits[s], sev) - truth_df[s].iloc[a]
            prof = np.full(m, need / (1 - np.exp(-0.6 * m * dt / tau)))
        elif f["fault_type"] == "battery_undervoltage":
            need = truth_df["battery_voltage"].iloc[a] - _target(limits["battery_voltage"], sev, upper=False)
            prof = need * ramp
        elif f["fault_type"] == "excessive_current":
            base = truth_df["battery_current"].iloc[a:b].to_numpy()
            prof = np.clip(_target(limits["battery_current"], sev) - base, 0, None) * ramp
        else:  # abnormal_discharge: sustained parasitic load
            prof = (0.8 if sev == "warning" else 1.4) * np.ones(m)
        phys.append({**f, "profile": prof})
    return phys


def _apply_sensor_faults(df: pd.DataFrame, faults: list[dict], limits: dict, rng) -> dict[str, np.ndarray]:
    """Mutates measured values; returns {fault_code: per-sample mask of samples that fault altered}."""
    n = len(df)
    masks = {}
    for f in faults:
        mask = np.zeros(n, dtype=bool)
        masks[f["fault_code"]] = mask
        a, b, s, sev = f["start_index"], f["end_index"], f["sensor_id"], f["severity"]
        lim = limits[s]
        col = df[s].to_numpy(dtype=float).copy()
        if f["fault_type"] == "sensor_drift":
            col[a:b] += np.linspace(0, _target(lim, sev) - col[a], b - a)
            mask[a:b] = True
        elif f["fault_type"] == "sensor_spike":
            idx = np.arange(a, b, 15)
            col[idx] = _target(lim, sev) + rng.normal(0, 0.5, len(idx))
            mask[idx] = True
        elif f["fault_type"] == "stuck_sensor":
            col[a:b] = round(col[a], 2)
            mask[a:b] = True
        elif f["fault_type"] == "missing_measurements":
            col[a:b] = np.nan
            mask[a:b] = True
        elif f["fault_type"] == "excessive_vibration":
            amp = _target(lim, sev) - (lim["normal_max"] + lim["normal_min"]) / 2
            k = np.arange(b - a)
            col[a:b] += amp * np.sign(np.sin(2 * np.pi * 0.37 * k + 0.3)) * (0.85 + 0.15 * rng.random(b - a))
            mask[a:b] = True
        else:
            continue
        df[s] = col
    return masks


def mask_runs(mask: np.ndarray) -> list[list[int]]:
    """Run-length encoding [[start, stop), ...] of a boolean mask (compact storage of affected samples)."""
    edges = np.diff(np.r_[0, np.asarray(mask, bool).astype(np.int8), 0])
    return [[int(a), int(b)] for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))]


def mask_from_runs(runs_list, n: int) -> np.ndarray:
    m = np.zeros(n, dtype=bool)
    for a, b in runs_list or []:
        m[int(a):int(b)] = True
    return m


def generate_telemetry(params: SimParams, limits: dict, fault_specs: list[dict] | None = None):
    """Simulate telemetry with optional faults.

    Returns (measured_df, ground_truth_events_df, truth_mask ndarray). ``measured_df`` contains only measurement and
    metadata columns; labels live exclusively in the returned ground-truth objects."""
    rng = np.random.default_rng(params.seed)
    faults = expand_faults(fault_specs or [], params.n_samples)
    truth0 = simulate(params, limits, [], rng=np.random.default_rng(params.seed))
    phys = _physical_profiles(faults, truth0, limits)
    truth = simulate(params, limits, phys, rng=rng) if phys else truth0
    measured = add_measurement_noise(truth, limits, rng)
    per_fault = _apply_sensor_faults(measured, [f for f in faults if f["fault_type"] not in PHYSICAL], limits, rng)
    # Physical faults: the truth covers the injection window AND the recovery tail of the fault's PRIMARY channel,
    # i.e. later samples where its deviation from an identical fault-free run still exceeds BOTH
    # max(3 sigma_noise, 1 % of the normal band) AND 10 % of its peak deviation (90 % recovery rule).
    # Secondary consequences such as a permanent SOC bookkeeping offset are not labelled as anomalies.
    for f in phys:
        a = f["start_index"]
        solo = simulate(params, limits, [f], rng=np.random.default_rng(params.seed))
        altered = np.zeros(params.n_samples, dtype=bool)
        s = f["sensor_id"]
        tol = max(3 * limits[s]["noise_sigma"], 0.01 * (limits[s]["normal_max"] - limits[s]["normal_min"]))
        dev = np.abs(solo[s].to_numpy() - truth0[s].to_numpy())
        if dev.max() > tol:
            altered |= dev > max(tol, 0.1 * dev.max())
        altered[:a] = False
        altered[a:f["end_index"]] = True
        last = int(np.flatnonzero(altered)[-1]) + 1
        f["effect_end_index"] = last
        per_fault[f["fault_code"]] = altered
    mask = np.zeros(params.n_samples, dtype=bool)
    for m in per_fault.values():
        mask |= m
    for f in faults:
        f.setdefault("effect_end_index", f["end_index"])
        for p in phys:
            if p["fault_code"] == f["fault_code"]:
                f["effect_end_index"] = p["effect_end_index"]
    ts = measured["timestamp"]
    events = pd.DataFrame([{
        "fault_code": f["fault_code"], "fault_type": f["fault_type"], "sensor_id": f["sensor_id"],
        "start_index": f["start_index"], "end_index": f["end_index"] - 1,
        "effect_end_index": f["effect_end_index"] - 1,
        "start_ts": ts.iloc[f["start_index"]], "end_ts": ts.iloc[f["end_index"] - 1],
        "duration_s": (f["end_index"] - f["start_index"]) * params.dt_s, "severity": f["severity"],
        "label": f"{f['fault_type']}:{f['severity']}", "group": f["group"],
        "affected_runs": mask_runs(per_fault.get(f["fault_code"], np.zeros(params.n_samples, bool))),
    } for f in faults], columns=["fault_code", "fault_type", "sensor_id", "start_index", "end_index",
                                  "effect_end_index", "start_ts", "end_ts", "duration_s", "severity", "label", "group",
                                  "affected_runs"])
    keep = ["sample_index", "timestamp", "scenario", "phase", *SENSORS]
    return measured[keep].copy(), events, mask
