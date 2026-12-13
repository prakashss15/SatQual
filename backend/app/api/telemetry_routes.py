"""Member 1 telemetry endpoints: generate, upload (validated CSV), process, query, statistics."""
from __future__ import annotations

import io
from typing import Literal

import numpy as np
import pandas as pd
from flask import Blueprint, current_app, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import ApiError
from app.api import int_arg, ok, parse_body
from app.config import load_sensor_limits, sensor_limits_for
from app.database import archive_service as arch
from app.database import repositories as repo
from app.database.models import Campaign, RawTelemetry, SensorDefinition
from app.extensions import db
from app.services.campaign_service import create_campaign
from app.services.telemetry_service import phases_of, reanalyse, series
from app.telemetry import SENSORS
from app.telemetry.fault_injection import FAULT_TYPES, generate_telemetry
from app.telemetry.sensor_simulator import SimParams
from app.utils.serialization import utcnow

bp = Blueprint("telemetry", __name__, url_prefix="/api/telemetry")
MAX_UPLOAD_ROWS = 100_000


class FaultIn(BaseModel):
    fault_type: str
    sensor: str | None = None
    start_index: int = Field(ge=0)
    duration_samples: int = Field(ge=1, le=100_000)
    severity: Literal["warning", "critical"] = "critical"


class GenerateIn(BaseModel):
    name: str = Field(default="Telemetry simulation", max_length=120)
    n_samples: int = Field(default=10000, ge=100, le=50_000)
    dt_s: float = Field(default=1.0, ge=0.1, le=60)
    seed: int = Field(default=42, ge=0, le=2 ** 31 - 1)
    scenario: Literal["ground", "orbit"] = "ground"
    faults: list[FaultIn] = Field(default_factory=list, max_length=20)
    initial: dict[str, float] = Field(default_factory=dict)
    process: bool = True


class ProcessIn(BaseModel):
    campaign_id: int
    phase: str | None = None


def _campaign(cid) -> Campaign:
    c = repo.get_campaign(cid)
    if c is None:
        raise ApiError("Campaign not found", 404)
    return c


def _summary(res) -> dict:
    return {"functional": res["functional"], "statistics": res["pre"]["stats"], "preprocessing_log": res["pre"]["log"],
            "rows_in": res["pre"]["rows_in"], "rows_out": res["pre"]["rows_out"], "anomaly_events": len(res["events"]),
            "evaluation": res["evaluation"], "isolation_forest": res["isolation_info"]}


@bp.post("/generate")
def generate():
    body = parse_body(GenerateIn)
    for f in body.faults:
        if f.fault_type not in FAULT_TYPES:
            raise ApiError(f"Unknown fault_type '{f.fault_type}'", 422, sorted(FAULT_TYPES))
        if f.start_index >= body.n_samples:
            raise ApiError("Fault start_index must be smaller than n_samples", 422)
    bad = set(body.initial) - {"battery_soc", "battery_temp", "obc_temp", "payload_temp"}
    if bad:
        raise ApiError(f"Unsupported initial conditions: {sorted(bad)}", 422)
    limits_cfg = load_sensor_limits(current_app.config["CONFIG_DIR"])
    p = SimParams(n_samples=body.n_samples, dt_s=body.dt_s, seed=body.seed, scenario=body.scenario,
                  phase="standalone", initial=body.initial)
    try:
        raw, truth, mask = generate_telemetry(p, sensor_limits_for(limits_cfg, body.scenario),
                                              [f.model_dump() for f in body.faults])
    except ValueError as e:
        raise ApiError(str(e), 422) from None
    c = create_campaign(body.name, "custom", body.seed, kind="telemetry",
                        options={"telemetry": {"n_samples": body.n_samples, "dt_s": body.dt_s, "scenario": body.scenario,
                                               "faults": [f.model_dump() for f in body.faults], "initial": body.initial}})
    c.telemetry_scenario = body.scenario
    c.sensor_limits_snapshot = limits_cfg
    c.status, c.started_at = "RUNNING", utcnow()
    db.session.commit()
    arch.store_raw_batch(c, "standalone", raw, "synthetic", body.scenario, body.seed, body.dt_s)
    arch.store_ground_truth(c, "standalone", truth)
    db.session.commit()
    out = {"campaign": None, "records": len(raw) * len(SENSORS), "samples": len(raw), "faults": truth.to_dict("records"),
           "truth_fraction": float(mask.mean())}
    if body.process:
        res = reanalyse(c, "standalone", current_app.config["CONFIG_DIR"], True, True)
        out["analysis"] = _summary(res)
    c.status, c.finished_at, c.progress_pct, c.stage_index = "COMPLETED", utcnow(), 100.0, 1
    db.session.commit()
    out["campaign"] = c.to_dict()
    return ok(out, 201)


@bp.post("/upload")
def upload():
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ApiError("Multipart field 'file' (CSV) is required", 400)
    if not f.filename.lower().endswith(".csv"):
        raise ApiError("Only .csv files are accepted", 415)
    scenario = request.form.get("scenario", "ground")
    if scenario not in ("ground", "orbit"):
        raise ApiError("scenario must be ground or orbit", 422)
    name = (request.form.get("name") or f.filename)[:120]
    try:
        df = pd.read_csv(io.BytesIO(f.read()), nrows=MAX_UPLOAD_ROWS + 1)
    except Exception as e:  # noqa: BLE001
        raise ApiError(f"Could not parse CSV: {e}", 422) from None
    if len(df) > MAX_UPLOAD_ROWS:
        raise ApiError(f"Upload exceeds {MAX_UPLOAD_ROWS} rows", 413)
    if "timestamp" not in df.columns:
        raise ApiError("CSV must contain a 'timestamp' column (ISO-8601, UTC)", 422)
    present = [s for s in SENSORS if s in df.columns]
    if not present:
        raise ApiError(f"CSV must contain at least one sensor column of {SENSORS}", 422)
    unknown = [c for c in df.columns if c not in SENSORS + ["timestamp", "sample_index"]]
    ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    if ts.isna().all():
        raise ApiError("No parseable timestamps", 422)
    df = df.assign(timestamp=ts)[ts.notna()].sort_values("timestamp")
    df = df.drop_duplicates("timestamp").reset_index(drop=True)
    df["sample_index"] = np.arange(len(df))
    for s in SENSORS:
        df[s] = pd.to_numeric(df[s], errors="coerce") if s in df else np.nan
    dt = float(np.median(np.diff(df["timestamp"].astype("int64"))) / 1e9) if len(df) > 1 else 1.0
    if not 0.01 <= dt <= 3600:
        raise ApiError(f"Median sampling interval {dt} s outside 0.01 .. 3600 s", 422)
    limits_cfg = load_sensor_limits(current_app.config["CONFIG_DIR"])
    c = create_campaign(name, "custom", 0, kind="telemetry", options={"telemetry": {"scenario": scenario, "dt_s": dt}})
    c.data_source, c.telemetry_scenario, c.sensor_limits_snapshot = "uploaded", scenario, limits_cfg
    c.status, c.started_at = "RUNNING", utcnow()
    db.session.commit()
    try:
        arch.store_raw_batch(c, "uploaded", df, "uploaded", scenario, None, dt)
    except arch.DuplicateIngestion as e:
        db.session.rollback()
        raise ApiError(str(e), 409) from None
    db.session.commit()
    res = reanalyse(c, "uploaded", current_app.config["CONFIG_DIR"], True, True)
    c.status, c.finished_at, c.progress_pct, c.stage_index = "COMPLETED", utcnow(), 100.0, 1
    db.session.commit()
    return ok({"campaign": c.to_dict(), "samples": len(df), "sensors_present": present,
               "sensors_missing": [s for s in SENSORS if s not in present], "ignored_columns": unknown,
               "sampling_interval_s": dt, "analysis": _summary(res),
               "note": "Uploaded data has no ground truth: evaluation metrics are unavailable."}, 201)


@bp.post("/process")
def process():
    body = parse_body(ProcessIn)
    c = _campaign(body.campaign_id)
    phase = body.phase or (phases_of(c.id) or [None])[0]
    if phase is None:
        raise ApiError("Campaign has no telemetry", 404)
    try:
        res = reanalyse(c, phase, current_app.config["CONFIG_DIR"], store_processed=True, store_detection=False)
    except LookupError as e:
        raise ApiError(str(e), 404) from None
    return ok({"campaign_id": c.id, "phase": phase, **_summary(res)})


@bp.get("")
def get_telemetry():
    cid = int_arg("campaign_id")
    c = _campaign(cid) if cid else repo.latest_campaign(True, None)
    if c is None:
        raise ApiError("No campaign with telemetry available", 404)
    phases = phases_of(c.id)
    phase = request.args.get("phase") or (phases[-1] if phases else None)
    if request.args.get("mode") == "records":
        args = dict(request.args)
        args["campaign_id"] = c.id
        if phase:
            args["phase"] = phase
        return ok(repo.browse("raw_telemetry", args))
    if phase is None:
        raise ApiError("Campaign has no telemetry", 404)
    sensors = [s for s in (request.args.get("sensors") or "").split(",") if s]
    try:
        data = series(c, phase, sensors, int_arg("max_points", 2000, 50, 10000), current_app.config["CONFIG_DIR"],
                      repo.parse_time(request.args.get("from")), repo.parse_time(request.args.get("to")))
    except LookupError as e:
        raise ApiError(str(e), 404) from None
    return ok({"campaign": c.to_dict(), "phases": phases, **data})


@bp.get("/statistics")
def statistics():
    c = _campaign(int_arg("campaign_id"))
    phase = request.args.get("phase")
    stmt = select(RawTelemetry.sensor_id, func.count(RawTelemetry.id), func.count(RawTelemetry.value),
                  func.min(RawTelemetry.value), func.max(RawTelemetry.value), func.avg(RawTelemetry.value),
                  func.avg(RawTelemetry.value * RawTelemetry.value), func.min(RawTelemetry.timestamp),
                  func.max(RawTelemetry.timestamp)).where(RawTelemetry.campaign_id == c.id)
    if phase:
        stmt = stmt.where(RawTelemetry.phase == phase)
    import time
    t0 = time.perf_counter()
    rows = db.session.execute(stmt.group_by(RawTelemetry.sensor_id)).all()
    ms = (time.perf_counter() - t0) * 1000
    defs = {d.id: d for d in SensorDefinition.query}
    out = []
    for sid, n, nv, mn, mx, avg, ms2, t0_, t1_ in rows:
        std = float(np.sqrt(max(ms2 - avg * avg, 0.0))) if avg is not None else None
        out.append({"sensor_id": sid, "unit": defs[sid].unit if sid in defs else None, "records": n, "valid": nv,
                    "missing": n - nv, "min": mn, "max": mx, "mean": avg, "std": std,
                    "rms": float(np.sqrt(ms2)) if ms2 is not None else None,
                    "first": repo.iso_utc(t0_), "last": repo.iso_utc(t1_)})
    return ok({"campaign_id": c.id, "phase": phase, "sensors": out, "query_ms": round(ms, 3)})


@bp.get("/sensors")
def sensors():
    return ok([d.to_dict() for d in SensorDefinition.query.order_by(SensorDefinition.id)])


@bp.get("/fault-types")
def fault_types():
    return ok([{"fault_type": k, "default_sensor": v} for k, v in FAULT_TYPES.items()])
