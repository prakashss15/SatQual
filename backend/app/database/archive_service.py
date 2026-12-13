"""Write side of the archive: short transactions, batch inserts, duplicate-ingestion protection.

Vibration storage strategy:
  * runs with <= ROW_STORAGE_LIMIT samples are stored row-wise in vibration_samples (queryable by SQL);
  * larger runs are written to a compressed NumPy .npz file under a server-controlled directory
    (datasets/campaigns/<code>/vibration/), with path, SHA-256 checksum and summary statistics in vibration_runs.
"""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

import numpy as np
import pandas as pd
from flask import current_app
from sqlalchemy import insert

from app.database.models import (AnomalyEvaluation, AnomalyEvent, Campaign, GroundTruthFault, HealthSample,
                                 ModalResult, ProcessedTelemetry, QualificationResult, RawTelemetry, ReportMetadata,
                                 StructuralCalculation, StructuralModel, TelemetryBatch, VibrationRun, VibrationSample)
from app.extensions import db
from app.telemetry import SENSORS
from app.utils.files import contained, safe_name, sha256_file
from app.utils.serialization import jsonable

ROW_STORAGE_LIMIT = 20_000
CHUNK = 20_000


class DuplicateIngestion(Exception):
    pass


def storage_root() -> Path:
    return Path(current_app.config["STORAGE_ROOT"]).resolve()


def rel(path: Path) -> str:
    return contained(storage_root(), path).relative_to(storage_root()).as_posix()


def abs_path(relative: str) -> Path:
    return contained(storage_root(), storage_root() / relative)


def campaign_dir(campaign: Campaign, kind: str) -> Path:
    """kind: datasets | results. Server-controlled per-campaign directory."""
    base = Path(current_app.config["DATASETS_DIR"] if kind == "datasets" else current_app.config["RESULTS_DIR"])
    d = contained(base, base / "campaigns" / safe_name(campaign.code))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _naive_utc(ts) -> list:
    s = pd.to_datetime(pd.Series(ts), utc=True).dt.tz_convert(None)
    return [t.to_pydatetime() for t in s]


def _nan_to_none(a):
    a = np.asarray(a, dtype=float)
    return [None if not np.isfinite(v) else float(v) for v in a]


def _bulk(model, rows: list[dict]):
    for i in range(0, len(rows), CHUNK):
        db.session.execute(insert(model), rows[i:i + CHUNK])


def telemetry_checksum(df: pd.DataFrame) -> str:
    buf = io.StringIO()
    cols = [c for c in ["sample_index", "timestamp", *SENSORS] if c in df]
    df[cols].to_csv(buf, index=False, float_format="%.9g")
    return hashlib.sha256(buf.getvalue().encode()).hexdigest()


# ------------------------------------------------------------------------------------------------ telemetry
def store_raw_batch(campaign: Campaign, phase: str, raw: pd.DataFrame, source: str, scenario: str,
                    seed: int | None, dt: float) -> TelemetryBatch:
    checksum = telemetry_checksum(raw)
    if TelemetryBatch.query.filter_by(campaign_id=campaign.id, checksum=checksum).first():
        raise DuplicateIngestion("Identical telemetry has already been ingested for this campaign")
    if TelemetryBatch.query.filter_by(campaign_id=campaign.id, phase=phase).first():
        raise DuplicateIngestion(f"Phase '{phase}' already has archived raw telemetry for this campaign")
    batch = TelemetryBatch(campaign_id=campaign.id, phase=phase, source=source, record_count=len(raw) * len(SENSORS),
                           sample_count=len(raw), checksum=checksum, scenario=scenario, seed=seed,
                           sampling_interval_s=dt)
    db.session.add(batch)
    db.session.flush()
    ts = _naive_utc(raw["timestamp"])
    idx = raw["sample_index"].astype(int).tolist()
    rows = []
    for s in SENSORS:
        vals = pd.to_numeric(raw[s], errors="coerce").to_numpy(dtype=float)
        for k in range(len(raw)):
            v = vals[k]
            ok = np.isfinite(v)
            rows.append({"batch_id": batch.id, "campaign_id": campaign.id, "satellite_id": campaign.satellite_id,
                         "sensor_id": s, "phase": phase, "sample_index": idx[k], "timestamp": ts[k],
                         "value": float(v) if ok else None, "quality": "OK" if ok else "MISSING",
                         "scenario": scenario})
    _bulk(RawTelemetry, rows)
    return batch


def store_processed(campaign: Campaign, batch: TelemetryBatch, phase: str, long_df: pd.DataFrame):
    ts = _naive_utc(long_df["timestamp"])
    cols = {c: _nan_to_none(long_df[c]) for c in ("value_clean", "value_ma", "value_median", "rolling_mean",
                                                  "rolling_std", "rolling_min", "rolling_max", "rolling_rms",
                                                  "robust_z")}
    si = long_df["sample_index"].astype(int).to_numpy()
    sens = long_df["sensor_id"].to_numpy()
    q = long_df["quality_flag"].to_numpy()
    st = long_df["threshold_state"].astype(int).to_numpy()
    sh = long_df["sensor_health"].to_numpy()
    rows = [{"campaign_id": campaign.id, "batch_id": batch.id, "sensor_id": sens[k], "phase": phase,
             "sample_index": int(si[k]), "timestamp": ts[k], **{c: v[k] for c, v in cols.items()},
             "quality_flag": q[k], "threshold_state": int(st[k]), "sensor_health": sh[k]} for k in range(len(long_df))]
    _bulk(ProcessedTelemetry, rows)


def store_health(campaign: Campaign, phase: str, meta: pd.DataFrame, overall, reasons, iforest_score=None):
    ts = _naive_utc(meta["timestamp"])
    si = meta["sample_index"].astype(int).to_numpy()
    sc = _nan_to_none(iforest_score) if iforest_score is not None else [None] * len(si)
    rows = [{"campaign_id": campaign.id, "phase": phase, "sample_index": int(si[k]), "timestamp": ts[k],
             "state": str(overall[k]), "reason": (reasons[k] or None) and reasons[k][:400], "iforest_score": sc[k]}
            for k in range(len(si))]
    _bulk(HealthSample, rows)


def store_ground_truth(campaign: Campaign, phase: str, events: pd.DataFrame):
    if events is None or events.empty:
        return
    st, en = _naive_utc(events["start_ts"]), _naive_utc(events["end_ts"])
    rows = []
    for k, e in enumerate(events.to_dict("records")):
        rows.append({"campaign_id": campaign.id, "phase": phase, "fault_code": e["fault_code"],
                     "fault_type": e["fault_type"], "sensor_id": e["sensor_id"], "start_index": int(e["start_index"]),
                     "end_index": int(e["end_index"]), "effect_end_index": int(e.get("effect_end_index", e["end_index"])),
                     "start_ts": st[k], "end_ts": en[k], "duration_s": float(e["duration_s"]),
                     "severity": e["severity"], "label": e["label"], "group_code": e.get("group"),
                     "affected_runs": e.get("affected_runs") or []})
    _bulk(GroundTruthFault, rows)


def store_anomalies(campaign: Campaign, phase: str, events: list[dict]):
    if not events:
        return
    st = _naive_utc([e["start_ts"] for e in events])
    en = _naive_utc([e["end_ts"] for e in events])
    rows = [{"campaign_id": campaign.id, "phase": phase, "sensor_id": e["sensor_id"], "method": e["method"],
             "severity": e["severity"], "start_index": e["start_index"], "end_index": e["end_index"],
             "detection_index": e["detection_index"], "start_ts": st[k], "end_ts": en[k],
             "duration_s": e["duration_s"], "observed_value": e["observed_value"],
             "expected_range": e["expected_range"], "score": e["score"], "explanation": e["explanation"]}
            for k, e in enumerate(events)]
    _bulk(AnomalyEvent, rows)


def store_evaluation(campaign: Campaign, phase: str, evaluation: dict):
    for method, ev in evaluation.items():
        if not ev.get("available"):
            db.session.add(AnomalyEvaluation(campaign_id=campaign.id, phase=phase, method=method, available=False,
                                             note=ev.get("note")))
            continue
        s, e = ev["per_sample"], ev["per_event"]
        db.session.add(AnomalyEvaluation(
            campaign_id=campaign.id, phase=phase, method=method, available=True, tp=s["tp"], fp=s["fp"], tn=s["tn"],
            fn=s["fn"], accuracy=s["accuracy"], precision=s["precision"], recall=s["recall"], f1=s["f1"],
            false_positive_rate=s["false_positive_rate"], truth_events=e["truth_events"],
            detected_events=e["detected_events"], false_positive_events=e["false_positive_events"],
            mean_delay_s=e["mean_detection_delay_s"], details=jsonable(ev), note=ev.get("note")))


# ------------------------------------------------------------------------------------------------ structural
def store_structural(campaign: Campaign, label: str, mass: dict, stiff: dict, stress: dict, modal: dict,
                     extra: dict | None = None) -> StructuralModel:
    summary = jsonable({
        "total_mass_kg": mass["total_mass_kg"], "structural_mass_kg": mass["structural_mass_kg"],
        "structural_fraction": mass["structural_fraction"], "mass_deviation_pct": mass["mass_deviation_pct"],
        "inertia_kgm2": mass["inertia_kgm2"], "k_axial_N_m": stiff["k_axial_N_m"], "k_tip_x_N_m": stiff["k_tip_x_N_m"],
        "sdof": stiff["sdof"], "combined_stress_pa": stress["combined_stress_pa"],
        "factor_of_safety": stress["factor_of_safety"], "margin_of_safety": stress["margin_of_safety"],
        "first_frequency_hz": modal["first_frequency_hz"], "checks": modal["checks"],
        "cumulative_effective_mass_fraction": modal["cumulative_effective_mass_fraction"], **(extra or {})})
    sm = StructuralModel(campaign_id=campaign.id, satellite_id=campaign.satellite_id, label=label,
                         stiffness_factor=stiff["stiffness_factor"], damping_ratio=stiff["damping_ratio"],
                         total_mass_kg=mass["total_mass_kg"], cg_x_m=mass["cg_m"][0], cg_y_m=mass["cg_m"][1],
                         cg_z_m=mass["cg_m"][2], n_elements=modal["n_elements"], summary=summary)
    db.session.add(sm)
    db.session.flush()
    rows = [{"structural_model_id": sm.id, **c} for c in
            mass["calculations"] + stiff["calculations"] + stress["calculations"]]
    _bulk(StructuralCalculation, rows)
    _bulk(ModalResult, [{
        "structural_model_id": sm.id, "mode_number": m["mode"], "frequency_hz": m["frequency_hz"],
        "mode_type": m["mode_type"], "eff_mass_frac_x": m["effective_mass_fraction"]["X"],
        "eff_mass_frac_y": m["effective_mass_fraction"]["Y"], "eff_mass_frac_z": m["effective_mass_fraction"]["Z"],
        "residual": m["residual"], "shape": jsonable(m["shape"])} for m in modal["modes"]])
    return sm


def store_vibration_run(campaign: Campaign, model: StructuralModel | None, run_type: str, phase: str, axis: str,
                        fs: float, arrays: dict[str, np.ndarray], units: dict, excitation: dict,
                        summary: dict) -> VibrationRun:
    t = np.asarray(arrays["time_s"])
    n = len(t)
    run = VibrationRun(campaign_id=campaign.id, structural_model_id=model.id if model else None, run_type=run_type,
                       phase=phase, axis=axis, fs_hz=fs, sample_count=n, duration_s=float(n / fs), units=units,
                       excitation=jsonable(excitation), storage="rows" if n <= ROW_STORAGE_LIMIT else "npz",
                       summary=jsonable(summary))
    db.session.add(run)
    db.session.flush()
    if run.storage == "rows":
        b, d = arrays["base_accel"], arrays["rel_disp"]
        v, a = arrays.get("rel_vel"), arrays["abs_accel"]
        _bulk(VibrationSample, [{"run_id": run.id, "sample_index": k, "time_s": float(t[k]), "base_accel": float(b[k]),
                                 "rel_disp": float(d[k]), "rel_vel": None if v is None else float(v[k]),
                                 "abs_accel": float(a[k])} for k in range(n)])
    else:
        path = campaign_dir(campaign, "datasets") / "vibration" / f"{run_type}_{phase}_{axis}_run{run.id}.npz"
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, **{k: np.asarray(v) for k, v in arrays.items()})
        run.file_path = rel(path)
        run.file_checksum = sha256_file(path)
    return run


def load_vibration_arrays(run: VibrationRun) -> dict[str, np.ndarray]:
    if run.storage == "npz":
        p = abs_path(run.file_path)
        if sha256_file(p) != run.file_checksum:
            raise IOError(f"Checksum mismatch for {run.file_path}")
        with np.load(p) as z:
            return {k: z[k] for k in z.files}
    rows = db.session.execute(
        db.select(VibrationSample.time_s, VibrationSample.base_accel, VibrationSample.rel_disp,
                  VibrationSample.rel_vel, VibrationSample.abs_accel)
        .where(VibrationSample.run_id == run.id).order_by(VibrationSample.sample_index)).all()
    arr = np.array([[r[0], r[1], r[2], r[3] if r[3] is not None else np.nan, r[4]] for r in rows])
    return {"time_s": arr[:, 0], "base_accel": arr[:, 1], "rel_disp": arr[:, 2], "rel_vel": arr[:, 3],
            "abs_accel": arr[:, 4]}


def store_qualification(campaign: Campaign, result: dict):
    for r in result["criteria"]:
        v = r["value"]
        num = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        db.session.add(QualificationResult(
            campaign_id=campaign.id, criterion_id=r["criterion_id"], description=r["description"],
            metric=r["metric"], value_text=None if v is None else str(v), value_num=num,
            limit_text=str(r["limit"]), unit=r["unit"], operator=r["operator"], status=r["status"],
            required=r["required"], explanation=r["explanation"], source=r["source"]))
    campaign.qualification_status = result["overall"]


def register_artifact(campaign: Campaign, key: str, art_type: str, title: str, path: Path,
                      record_count: int | None = None, meta: dict | None = None) -> ReportMetadata:
    existing = ReportMetadata.query.filter_by(campaign_id=campaign.id, artifact_key=key).first()
    rec = existing or ReportMetadata(campaign_id=campaign.id, artifact_key=key)
    rec.artifact_type = art_type
    rec.title = title
    rec.file_path = rel(path)
    rec.checksum = sha256_file(path)
    rec.size_bytes = path.stat().st_size
    rec.record_count = record_count
    rec.meta = jsonable(meta or {})
    if not existing:
        db.session.add(rec)
    return rec
