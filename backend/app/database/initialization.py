"""Database initialisation, reference-data seeding, crash recovery and safe backup."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from flask import current_app

from app.config import load_satellite_config, load_sensor_limits
from app.database.models import Campaign, CampaignStage, SensorDefinition, Satellite
from app.extensions import db
from app.utils.serialization import utcnow


def seed_reference_data():
    """Idempotently insert the reference satellite and sensor definitions from YAML."""
    sat_cfg = load_satellite_config(current_app.config["CONFIG_DIR"])
    lim = load_sensor_limits(current_app.config["CONFIG_DIR"])
    s = sat_cfg["satellite"]
    if db.session.get(Satellite, s["id"]) is None:
        db.session.add(Satellite(id=s["id"], name=s["name"], sat_type=s["type"],
                                 target_mass_kg=float(s["target_mass_kg"]), config=sat_cfg))
    for sid, d in lim["sensors"].items():
        row = db.session.get(SensorDefinition, sid) or SensorDefinition(id=sid)
        row.name, row.unit, row.subsystem = d["name"], d["unit"], d["subsystem"]
        row.noise_sigma = d["noise_sigma"]
        for k in ("normal_min", "normal_max", "warning_min", "warning_max", "critical_min", "critical_max"):
            setattr(row, k, d[k])
        db.session.merge(row)
    db.session.commit()


def mark_interrupted_jobs() -> int:
    """Campaigns left RUNNING/PENDING by a previous process can never finish: mark them INTERRUPTED."""
    stale = Campaign.query.filter(Campaign.status.in_(["RUNNING"])).all()
    for c in stale:
        c.status = "INTERRUPTED"
        c.error_message = (c.error_message or "") + " Application restarted while the campaign was running."
        c.finished_at = utcnow()
        for st in CampaignStage.query.filter_by(campaign_id=c.id, status="RUNNING"):
            st.status = "FAILED"
            st.message = "Interrupted by application restart"
    db.session.commit()
    return len(stale)


def ensure_directories(app):
    for key in ("DATA_DIR", "DATASETS_DIR", "RESULTS_DIR"):
        Path(app.config[key]).mkdir(parents=True, exist_ok=True)
    for sub in ("raw", "processed", "vibration", "campaigns"):
        (Path(app.config["DATASETS_DIR"]) / sub).mkdir(parents=True, exist_ok=True)
    for sub in ("calculations", "graphs", "reports", "campaigns", "validation", "backups"):
        (Path(app.config["RESULTS_DIR"]) / sub).mkdir(parents=True, exist_ok=True)


def backup_database(dest: Path | None = None) -> Path:
    """Online, consistent copy using the SQLite backup API (safe while the app is running, WAL included)."""
    src_path = Path(current_app.config["DB_PATH"])
    dest = dest or Path(current_app.config["RESULTS_DIR"]) / "backups" / \
        f"satqual_backup_{utcnow().strftime('%Y%m%dT%H%M%SZ')}.db"
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(src_path), timeout=15)
    dst = sqlite3.connect(str(dest))
    try:
        with dst:
            src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dest
