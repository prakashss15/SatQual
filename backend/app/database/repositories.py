"""Read side of the archive: filtered, paginated, server-side queries. ORM / bound parameters only."""
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from flask import current_app
from sqlalchemy import String, func, or_, select

from app.database.models import (BROWSABLE, TABLE_DESCRIPTIONS, AnomalyEvaluation, AnomalyEvent, Campaign,
                                 HealthSample, ModalResult, ProcessedTelemetry, QualificationResult, RawTelemetry,
                                 ReportMetadata, Satellite, StructuralModel, VibrationRun)
from app.extensions import db
from app.utils.serialization import iso_utc, jsonable

MAX_PAGE_SIZE = 500


def parse_time(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    t = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo:
        t = t.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return t


def page_args(page, page_size) -> tuple[int, int]:
    page = max(1, int(page or 1))
    size = min(MAX_PAGE_SIZE, max(1, int(page_size or 50)))
    return page, size


def get_campaign(ref) -> Campaign | None:
    if ref is None:
        return None
    if isinstance(ref, int) or str(ref).isdigit():
        return db.session.get(Campaign, int(ref))
    return Campaign.query.filter_by(code=str(ref)).first()


def row_to_dict(obj) -> dict:
    out = {}
    for c in obj.__table__.columns:
        v = getattr(obj, c.name)
        out[c.name] = iso_utc(v) if isinstance(v, dt.datetime) else v
    return jsonable(out)


def _timed(stmt_fn):
    t0 = time.perf_counter()
    result = stmt_fn()
    return result, round((time.perf_counter() - t0) * 1000, 3)


def browse(table: str, args: dict) -> dict:
    """Generic allow-listed browser with server-side filtering and pagination."""
    model = BROWSABLE.get(table)
    if model is None:
        raise KeyError(table)
    cols = model.__table__.columns
    stmt = select(model)
    filters = []
    for key in ("campaign_id", "satellite_id", "sensor_id", "severity", "method", "phase", "run_type", "status",
                "state", "quality_flag", "quality"):
        if key in cols and args.get(key) not in (None, ""):
            val = args[key]
            filters.append(cols[key] == (int(val) if key == "campaign_id" else val))
    tcol = next((cols[c] for c in ("timestamp", "start_ts", "created_at") if c in cols), None)
    t_from, t_to = parse_time(args.get("from")), parse_time(args.get("to"))
    if tcol is not None and t_from:
        filters.append(tcol >= t_from)
    if tcol is not None and t_to:
        filters.append(tcol <= t_to)
    q = (args.get("search") or "").strip()
    if q:
        text_cols = [c for c in cols if isinstance(c.type, String)]
        if text_cols:
            filters.append(or_(*[c.ilike(f"%{q}%") for c in text_cols]))
    if filters:
        stmt = stmt.where(*filters)
    page, size = page_args(args.get("page"), args.get("page_size"))
    order_col = cols["id"] if "id" in cols else list(cols)[0]
    desc = args.get("order", "asc") == "desc"
    stmt = stmt.order_by(order_col.desc() if desc else order_col.asc())

    def run():
        total = db.session.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
        rows = db.session.execute(stmt.limit(size).offset((page - 1) * size)).scalars().all()
        return total, rows

    (total, rows), ms = _timed(run)
    return {"table": table, "columns": [c.name for c in cols], "page": page, "page_size": size, "total": total,
            "pages": (total + size - 1) // size, "query_ms": ms,
            "records": [_compact(row_to_dict(r)) for r in rows]}


def _compact(d: dict) -> dict:
    """Large JSON blobs are summarised in the browser; full content is available through exports."""
    out = {}
    for k, v in d.items():
        if isinstance(v, (dict, list)) and len(str(v)) > 400:
            out[k] = f"<{type(v).__name__} with {len(v)} entries; see export>"
        else:
            out[k] = v
    return out


def table_list() -> list[dict]:
    out = []
    for name, model in BROWSABLE.items():
        (n,), ms = _timed(lambda m=model: db.session.execute(select(func.count()).select_from(m)).one())
        out.append({"name": name, "description": TABLE_DESCRIPTIONS.get(name, ""), "rows": n, "count_ms": ms,
                    "columns": [{"name": c.name, "type": str(c.type), "nullable": c.nullable,
                                 "primary_key": c.primary_key,
                                 "foreign_key": [str(fk.column) for fk in c.foreign_keys]} for c in model.__table__.columns]})
    return out


def statistics() -> dict:
    def count(m, *where):
        s = select(func.count()).select_from(m)
        if where:
            s = s.where(*where)
        return db.session.execute(s).scalar_one()

    t0 = time.perf_counter()
    stats = {
        "satellites": count(Satellite), "campaigns": count(Campaign),
        "completed_campaigns": count(Campaign, Campaign.status == "COMPLETED"),
        "raw_telemetry_records": count(RawTelemetry), "processed_telemetry_records": count(ProcessedTelemetry),
        "health_samples": count(HealthSample), "anomaly_events": count(AnomalyEvent),
        "critical_anomalies": count(AnomalyEvent, AnomalyEvent.severity == "CRITICAL"),
        "vibration_runs": count(VibrationRun), "qualification_results": count(QualificationResult),
        "modal_results": count(ModalResult), "reports": count(ReportMetadata),
    }
    ms = (time.perf_counter() - t0) * 1000
    path = Path(current_app.config["DB_PATH"])
    size = sum(p.stat().st_size for p in [path, Path(str(path) + "-wal"), Path(str(path) + "-shm")] if p.exists())
    jm = db.session.execute(db.text("PRAGMA journal_mode")).scalar()
    fk = db.session.execute(db.text("PRAGMA foreign_keys")).scalar()
    ver = db.session.execute(db.text("SELECT sqlite_version()")).scalar()
    return {**stats, "database_file": path.name, "database_size_bytes": size, "journal_mode": jm,
            "foreign_keys": bool(fk), "sqlite_version": ver, "query_ms": round(ms, 3), "status": "connected"}


def latest_campaign(completed_only=True, kind: str | None = "qualification") -> Campaign | None:
    q = Campaign.query
    if completed_only:
        q = q.filter(Campaign.status == "COMPLETED")
    if kind:
        q = q.filter(Campaign.kind == kind)
    return q.order_by(Campaign.id.desc()).first()


def campaign_evaluations(campaign_id: int) -> list[dict]:
    rows = AnomalyEvaluation.query.filter_by(campaign_id=campaign_id).order_by(AnomalyEvaluation.phase,
                                                                               AnomalyEvaluation.method).all()
    return [row_to_dict(r) | {"details": r.details} for r in rows]


def structural_models(campaign_id: int) -> list[StructuralModel]:
    return StructuralModel.query.filter_by(campaign_id=campaign_id).order_by(StructuralModel.id).all()


def compare_campaigns(ids: list[int]) -> list[dict]:
    out = []
    for cid in ids:
        c = db.session.get(Campaign, cid)
        if not c:
            continue
        s = c.summary or {}
        out.append({"id": c.id, "code": c.code, "name": c.name, "scenario": c.scenario, "status": c.status,
                    "qualification_status": c.qualification_status,
                    "first_frequency_pre_hz": s.get("first_frequency_pre_hz"),
                    "first_frequency_post_hz": s.get("first_frequency_post_hz"),
                    "max_abs_frequency_shift_pct": s.get("max_abs_frequency_shift_pct"),
                    "total_mass_kg": s.get("total_mass_kg"),
                    "initial_functional_status": s.get("initial_functional_status"),
                    "final_functional_status": s.get("final_functional_status"),
                    "anomaly_events": AnomalyEvent.query.filter_by(campaign_id=cid).count(),
                    "random_response_rms_g": s.get("random_response_rms_g")})
    return out
