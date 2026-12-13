"""Satellite registry, system health and mission overview."""
from __future__ import annotations

from flask import Blueprint, current_app
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import ApiError
from app.api import ok, parse_body
from app.config import deep_merge, load_satellite_config, validate_satellite
from app.database import repositories as repo
from app.database.models import AnomalyEvent, Campaign, Satellite
from app.extensions import db
from app.services.simulation_manager import active_jobs

bp = Blueprint("satellites", __name__, url_prefix="/api")


@bp.get("/health")
def health():
    try:
        db.session.execute(select(1)).scalar()
        dbok = True
    except Exception:  # noqa: BLE001
        dbok = False
    return ok({"status": "ok" if dbok else "degraded", "database": "connected" if dbok else "unavailable",
               "active_jobs": active_jobs(), "version": "1.0.0"})


@bp.get("/overview")
def overview():
    sat = Satellite.query.order_by(Satellite.created_at).first()
    latest = repo.latest_campaign(True, "qualification")
    active = Campaign.query.filter(Campaign.status.in_(["RUNNING", "PENDING"]), Campaign.kind == "qualification") \
        .order_by(Campaign.id.desc()).first()
    recent = [c.to_dict() for c in Campaign.query.order_by(Campaign.id.desc()).limit(8)]
    stats = repo.statistics()
    s = (latest.summary or {}) if latest else {}
    tele = None
    if latest:
        from app.services.telemetry_service import series
        try:
            tele = series(latest, "post_test", ["battery_temp", "battery_voltage", "obc_temp", "accel_x"], 600,
                          current_app.config["CONFIG_DIR"])
        except LookupError:
            tele = None
    return ok({
        "satellite": sat.to_dict() if sat else None,
        "latest_campaign": latest.to_dict() if latest else None,
        "active_campaign": active.to_dict() if active else None,
        "health_status": s.get("final_functional_status"),
        "total_mass_kg": s.get("total_mass_kg"), "first_frequency_hz": s.get("first_frequency_pre_hz"),
        "qualification_status": latest.qualification_status if latest else None,
        "anomaly_count": AnomalyEvent.query.filter_by(campaign_id=latest.id).count() if latest else None,
        "database": stats, "recent_campaigns": recent, "telemetry": tele,
    })


class SatelliteIn(BaseModel):
    id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{1,31}$")
    name: str = Field(min_length=1, max_length=80)
    type: str = Field(default="3U CubeSat (educational reference design)", max_length=80)
    target_mass_kg: float = Field(gt=0, le=200)
    config_overrides: dict = Field(default_factory=dict)


class SatelliteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    type: str | None = Field(default=None, max_length=80)
    target_mass_kg: float | None = Field(default=None, gt=0, le=200)
    config_overrides: dict = Field(default_factory=dict)


def _validated(cfg: dict) -> dict:
    try:
        return validate_satellite(cfg)
    except Exception as e:  # pydantic ValidationError -> 422 with message
        raise ApiError(f"Invalid satellite configuration: {e}", 422) from None


@bp.get("/satellites")
def list_satellites():
    return ok([s.to_dict() for s in Satellite.query.order_by(Satellite.created_at)])


@bp.post("/satellites")
def create_satellite():
    body = parse_body(SatelliteIn)
    if db.session.get(Satellite, body.id):
        raise ApiError(f"Satellite {body.id} already exists", 409)
    cfg = deep_merge(load_satellite_config(current_app.config["CONFIG_DIR"]), body.config_overrides)
    cfg["satellite"].update({"id": body.id, "name": body.name, "type": body.type, "target_mass_kg": body.target_mass_kg})
    cfg = _validated(cfg)
    s = Satellite(id=body.id, name=body.name, sat_type=body.type, target_mass_kg=body.target_mass_kg, config=cfg)
    db.session.add(s)
    db.session.commit()
    return ok(s.to_dict(full=True), 201)


@bp.get("/satellites/<sat_id>")
def get_satellite(sat_id):
    s = db.session.get(Satellite, sat_id)
    if not s:
        raise ApiError("Satellite not found", 404)
    return ok(s.to_dict(full=True))


@bp.put("/satellites/<sat_id>")
def update_satellite(sat_id):
    s = db.session.get(Satellite, sat_id)
    if not s:
        raise ApiError("Satellite not found", 404)
    body = parse_body(SatelliteUpdate)
    cfg = deep_merge(s.config, body.config_overrides)
    if body.name:
        s.name = cfg["satellite"]["name"] = body.name
    if body.type:
        s.sat_type = cfg["satellite"]["type"] = body.type
    if body.target_mass_kg:
        s.target_mass_kg = cfg["satellite"]["target_mass_kg"] = body.target_mass_kg
    s.config = _validated(cfg)
    db.session.commit()
    return ok(s.to_dict(full=True))
