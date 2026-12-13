"""Member 1 end-to-end telemetry analysis: preprocess -> detect (3 methods) -> health -> evaluate."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.config import sensor_limits_for
from app.telemetry import SENSORS
from app.telemetry.anomaly_detection import (IsolationForestDetector, build_events, detect_statistical,
                                             detect_threshold)
from app.telemetry.evaluation import evaluate_methods
from app.telemetry.fault_injection import generate_telemetry
from app.telemetry.health_monitor import classify, functional_status
from app.telemetry.preprocessing import preprocess
from app.telemetry.sensor_simulator import SimParams

_REF_CACHE: dict = {}


def reference_detector(limits_cfg: dict, scenario: str, dt: float) -> IsolationForestDetector:
    """Isolation Forest fitted on a healthy reference run generated with an independent seed (cached)."""
    icfg = limits_cfg["anomaly"]["isolation_forest"]
    key = (scenario, dt, int(icfg["reference_samples"]), int(icfg["seed"]), int(icfg["n_estimators"]),
           float(icfg["validation_quantile"]))
    if key in _REF_CACHE:
        return _REF_CACHE[key]
    limits = sensor_limits_for(limits_cfg, scenario)
    ref_params = SimParams(n_samples=int(icfg["reference_samples"]), dt_s=dt, seed=int(icfg["seed"]) + 100_003,
                           scenario=scenario, phase="reference")
    raw, _, _ = generate_telemetry(ref_params, limits, [])
    pre = preprocess(raw, limits, {**limits_cfg["missing_data"], **limits_cfg["preprocessing"]})
    det = IsolationForestDetector(icfg).fit(pre["clean"])
    det.info["reference_seed"] = ref_params.seed
    det.info["scenario"] = scenario
    _REF_CACHE[key] = det
    return det


def analyse(raw: pd.DataFrame, limits_cfg: dict, scenario: str, truth_mask=None, truth_events=None,
            use_isolation_forest: bool = True) -> dict:
    limits = sensor_limits_for(limits_cfg, scenario)
    settings = {**limits_cfg["missing_data"], **limits_cfg["preprocessing"]}
    acfg = limits_cfg["anomaly"]
    pre = preprocess(raw, limits, settings)
    ts = pre["meta"]["timestamp"]
    dt = float(np.median(np.diff(ts.astype("int64").to_numpy())) / 1e9) if len(ts) > 1 else float(limits_cfg["sampling_interval_s"])

    thr = detect_threshold(pre["valid"], limits, acfg)
    stat = detect_statistical(pre["valid"], limits, acfg["statistical"])
    iso = None
    iso_info = None
    if use_isolation_forest:
        det = reference_detector(limits_cfg, scenario, dt)
        iso = det.predict(pre["clean"])
        iso_info = det.info
    health = classify(thr, limits_cfg["missing_data"])
    func = functional_status(health["overall"])
    events = build_events(pre["meta"], pre["valid"], limits, thr, stat, iso, dt,
                          int(acfg.get("event_merge_gap_samples", 5)), int(acfg.get("persistence_samples", 3)))

    preds = {
        "threshold": ((thr["states"] > 0) | thr["stuck"] | thr["missing"]).any(axis=1).to_numpy(),
        "statistical": stat["flags"].any(axis=1).to_numpy(),
    }
    if iso is not None:
        preds["isolation_forest"] = np.asarray(iso["flags"], bool)
    preds["combined_any"] = np.logical_or.reduce(list(preds.values()))
    if truth_mask is not None and len(truth_mask) != len(pre["meta"]):
        # rows removed in preprocessing: align truth by sample_index
        idx = pre["meta"]["sample_index"].to_numpy()
        truth_mask = np.asarray(truth_mask)[idx]
    ev = evaluate_methods(truth_mask, truth_events, preds, dt, int(acfg.get("event_detection_tolerance_samples", 30)))
    return {"pre": pre, "threshold": thr, "statistical": stat, "isolation": iso, "isolation_info": iso_info,
            "health": health, "functional": func, "events": events, "predictions": preds, "evaluation": ev,
            "dt": dt, "limits": limits, "scenario": scenario}


def processed_long(result: dict) -> pd.DataFrame:
    """Long-format processed table (one row per sample x sensor) for archiving / export."""
    pre = result["pre"]
    meta = pre["meta"].reset_index(drop=True)
    frames = []
    for s in SENSORS:
        f = pre["features"]
        frames.append(pd.DataFrame({
            "sample_index": meta["sample_index"].to_numpy(), "timestamp": meta["timestamp"].to_numpy(),
            "sensor_id": s, "value_clean": pre["clean"][s].to_numpy(), "value_ma": f[f"{s}__ma"].to_numpy(),
            "value_median": f[f"{s}__median"].to_numpy(), "rolling_mean": f[f"{s}__roll_mean"].to_numpy(),
            "rolling_std": f[f"{s}__roll_std"].to_numpy(), "rolling_min": f[f"{s}__roll_min"].to_numpy(),
            "rolling_max": f[f"{s}__roll_max"].to_numpy(), "rolling_rms": f[f"{s}__roll_rms"].to_numpy(),
            "quality_flag": pre["quality"][s].to_numpy(), "threshold_state": result["threshold"]["states"][s].to_numpy(),
            "robust_z": result["statistical"]["z"][s].to_numpy(),
            "sensor_health": result["health"]["per_sensor"][s].to_numpy(),
        }))
    return pd.concat(frames, ignore_index=True)


def processed_wide(result: dict) -> pd.DataFrame:
    pre = result["pre"]
    out = pre["meta"].reset_index(drop=True).copy()
    for s in SENSORS:
        out[s] = pre["clean"][s].to_numpy()
        out[f"{s}_ma"] = pre["features"][f"{s}__ma"].to_numpy()
        out[f"{s}_quality"] = pre["quality"][s].to_numpy()
    out["health_state"] = result["health"]["overall"]
    out["health_reason"] = result["health"]["reasons"]
    for m, p in result["predictions"].items():
        out[f"flag_{m}"] = p
    if result["isolation"] is not None:
        out["iforest_score"] = result["isolation"]["score"]
    return out
