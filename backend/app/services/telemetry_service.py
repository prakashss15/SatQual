"""Standalone (Member 1) telemetry workflows on archived data: load, re-process, re-detect, plot series."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import delete, select

from app.config import load_sensor_limits, sensor_limits_for
from app.database import archive_service as arch
from app.database.models import (AnomalyEvaluation, AnomalyEvent, Campaign, GroundTruthFault, HealthSample,
                                 ProcessedTelemetry, RawTelemetry, TelemetryBatch)
from app.extensions import db
from app.telemetry import SENSORS
from app.telemetry.fault_injection import mask_from_runs
from app.telemetry.pipeline import analyse, processed_long
from app.utils.serialization import downsample_indices, iso_utc


def limits_cfg_for(campaign: Campaign, config_dir) -> dict:
    return campaign.sensor_limits_snapshot or load_sensor_limits(config_dir)


def load_raw_wide(campaign_id: int, phase: str) -> pd.DataFrame:
    rows = db.session.execute(
        select(RawTelemetry.sample_index, RawTelemetry.timestamp, RawTelemetry.sensor_id, RawTelemetry.value)
        .where(RawTelemetry.campaign_id == campaign_id, RawTelemetry.phase == phase)).all()
    if not rows:
        raise LookupError(f"No raw telemetry for campaign {campaign_id}, phase '{phase}'")
    df = pd.DataFrame(rows, columns=["sample_index", "timestamp", "sensor_id", "value"])
    wide = df.pivot(index="sample_index", columns="sensor_id", values="value")
    wide["timestamp"] = df.groupby("sample_index")["timestamp"].first()
    wide = wide.reset_index()
    wide.columns.name = None
    for s in SENSORS:
        if s not in wide:
            wide[s] = np.nan
    wide["timestamp"] = pd.to_datetime(wide["timestamp"], utc=True)
    return wide.sort_values("sample_index").reset_index(drop=True)


def load_truth(campaign_id: int, phase: str, n: int):
    rows = GroundTruthFault.query.filter_by(campaign_id=campaign_id, phase=phase).all()
    camp = db.session.get(Campaign, campaign_id)
    if camp.data_source == "uploaded":
        return None, None
    batch = TelemetryBatch.query.filter_by(campaign_id=campaign_id, phase=phase).first()
    if batch is None or batch.source != "synthetic":
        return None, None
    ev = pd.DataFrame([{"fault_code": r.fault_code, "fault_type": r.fault_type, "sensor_id": r.sensor_id,
                        "start_index": r.start_index, "end_index": r.end_index, "effect_end_index": r.effect_end_index,
                        "severity": r.severity} for r in rows],
                      columns=["fault_code", "fault_type", "sensor_id", "start_index", "end_index", "effect_end_index",
                               "severity"])
    mask = np.zeros(n, dtype=bool)
    for r in rows:
        mask |= mask_from_runs(r.affected_runs, n)
    return mask, ev


def reanalyse(campaign: Campaign, phase: str, config_dir, store_processed: bool, store_detection: bool) -> dict:
    raw = load_raw_wide(campaign.id, phase)
    mask, truth = load_truth(campaign.id, phase, int(raw["sample_index"].max()) + 1)
    cfg = limits_cfg_for(campaign, config_dir)
    res = analyse(raw, cfg, campaign.telemetry_scenario, mask, truth)
    if store_processed:
        db.session.execute(delete(ProcessedTelemetry).where(ProcessedTelemetry.campaign_id == campaign.id,
                                                            ProcessedTelemetry.phase == phase))
        db.session.execute(delete(HealthSample).where(HealthSample.campaign_id == campaign.id, HealthSample.phase == phase))
        batch = TelemetryBatch.query.filter_by(campaign_id=campaign.id, phase=phase).one()
        arch.store_processed(campaign, batch, phase, processed_long(res))
        arch.store_health(campaign, phase, res["pre"]["meta"], res["health"]["overall"], res["health"]["reasons"],
                          None if res["isolation"] is None else res["isolation"]["score"])
    if store_detection:
        db.session.execute(delete(AnomalyEvent).where(AnomalyEvent.campaign_id == campaign.id, AnomalyEvent.phase == phase))
        db.session.execute(delete(AnomalyEvaluation).where(AnomalyEvaluation.campaign_id == campaign.id,
                                                           AnomalyEvaluation.phase == phase))
        arch.store_anomalies(campaign, phase, res["events"])
        arch.store_evaluation(campaign, phase, res["evaluation"])
    db.session.commit()
    return res


def phases_of(campaign_id: int) -> list[str]:
    return [b.phase for b in TelemetryBatch.query.filter_by(campaign_id=campaign_id).order_by(TelemetryBatch.id)]


def series(campaign: Campaign, phase: str, sensors: list[str], max_points: int, config_dir,
           t_from=None, t_to=None) -> dict:
    """Downsampled plotting series: raw value, cleaned value, moving average, health state, limits, events."""
    sensors = [s for s in sensors if s in SENSORS] or SENSORS
    n_total = db.session.execute(select(db.func.max(RawTelemetry.sample_index)).where(
        RawTelemetry.campaign_id == campaign.id, RawTelemetry.phase == phase)).scalar()
    if n_total is None:
        raise LookupError(f"No telemetry for phase '{phase}'")
    base = select(RawTelemetry.sample_index).where(RawTelemetry.campaign_id == campaign.id, RawTelemetry.phase == phase,
                                                   RawTelemetry.sensor_id == sensors[0])
    if t_from:
        base = base.where(RawTelemetry.timestamp >= t_from)
    if t_to:
        base = base.where(RawTelemetry.timestamp <= t_to)
    all_idx = np.array(db.session.execute(base.order_by(RawTelemetry.sample_index)).scalars().all(), dtype=int)
    if len(all_idx) == 0:
        return {"phase": phase, "n_total": int(n_total) + 1, "n_returned": 0, "sensors": {}, "timestamps": []}
    keep = all_idx[downsample_indices(len(all_idx), max_points)].tolist()
    raw = db.session.execute(select(RawTelemetry.sample_index, RawTelemetry.timestamp, RawTelemetry.sensor_id,
                                    RawTelemetry.value).where(
        RawTelemetry.campaign_id == campaign.id, RawTelemetry.phase == phase, RawTelemetry.sensor_id.in_(sensors),
        RawTelemetry.sample_index.in_(keep))).all()
    proc = db.session.execute(select(ProcessedTelemetry.sample_index, ProcessedTelemetry.sensor_id,
                                     ProcessedTelemetry.value_clean, ProcessedTelemetry.value_ma,
                                     ProcessedTelemetry.quality_flag, ProcessedTelemetry.threshold_state).where(
        ProcessedTelemetry.campaign_id == campaign.id, ProcessedTelemetry.phase == phase,
        ProcessedTelemetry.sensor_id.in_(sensors), ProcessedTelemetry.sample_index.in_(keep))).all()
    health = db.session.execute(select(HealthSample.sample_index, HealthSample.state, HealthSample.iforest_score).where(
        HealthSample.campaign_id == campaign.id, HealthSample.phase == phase, HealthSample.sample_index.in_(keep))).all()
    pos = {k: i for i, k in enumerate(keep)}
    ts = [None] * len(keep)
    out = {s: {"raw": [None] * len(keep), "clean": [None] * len(keep), "ma": [None] * len(keep),
               "quality": [None] * len(keep), "state": [None] * len(keep)} for s in sensors}
    for si, t, s, v in raw:
        i = pos[si]
        ts[i] = iso_utc(t)
        out[s]["raw"][i] = v
    for si, s, vc, vm, q, stt in proc:
        i = pos[si]
        out[s]["clean"][i], out[s]["ma"][i], out[s]["quality"][i], out[s]["state"][i] = vc, vm, q, stt
    hs = [None] * len(keep)
    sc = [None] * len(keep)
    for si, st, score in health:
        hs[pos[si]] = st
        sc[pos[si]] = score
    lim = sensor_limits_for(limits_cfg_for(campaign, config_dir), campaign.telemetry_scenario)
    return {"phase": phase, "n_total": int(n_total) + 1, "n_in_range": int(len(all_idx)), "n_returned": len(keep),
            "sample_index": keep, "timestamps": ts, "health": hs, "iforest_score": sc,
            "sensors": {s: {**out[s], "limits": {k: lim[s][k] for k in lim[s] if k != "scenario_overrides"}}
                        for s in sensors},
            "note": "Downsampled for plotting; full-resolution data available via exports."}
