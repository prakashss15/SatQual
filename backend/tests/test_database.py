"""Member 2 tests: initialisation, constraints, bulk insert, duplicates, queries, export, persistence, backup."""
import sqlite3

import pytest
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.config import TestSettings, sensor_limits_for
from app.database import archive_service as arch
from app.database import repositories as repo
from app.database.export_service import query_export
from app.database.initialization import backup_database
from app.database.models import Campaign, RawTelemetry, SensorDefinition
from app.extensions import db
from app.services.campaign_service import create_campaign
from app.telemetry.fault_injection import generate_telemetry
from app.telemetry.sensor_simulator import SimParams


def _raw(limits_cfg, n=200, seed=1):
    raw, truth, _ = generate_telemetry(SimParams(n_samples=n, seed=seed), sensor_limits_for(limits_cfg, "ground"), [])
    return raw


def test_initialisation_and_pragmas(app):
    with app.app_context():
        assert SensorDefinition.query.count() == 11
        assert db.session.execute(db.text("PRAGMA foreign_keys")).scalar() == 1
        assert db.session.execute(db.text("PRAGMA journal_mode")).scalar() == "wal"


def test_foreign_key_enforced(app):
    with app.app_context():
        db.session.add(Campaign(code="X1", satellite_id="NO-SUCH-SAT", name="x"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_check_constraint_enforced(app):
    with app.app_context():
        c = create_campaign("c", "healthy", 1)
        c.status = "BOGUS"
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_bulk_insert_duplicate_prevention_and_query(app, limits_cfg):
    with app.app_context():
        c = create_campaign("db test", "healthy", 1)
        raw = _raw(limits_cfg)
        b = arch.store_raw_batch(c, "baseline", raw, "synthetic", "ground", 1, 1.0)
        db.session.commit()
        assert RawTelemetry.query.filter_by(batch_id=b.id).count() == 200 * 11
        with pytest.raises(arch.DuplicateIngestion):
            arch.store_raw_batch(c, "post_test", raw, "synthetic", "ground", 1, 1.0)   # same checksum
        db.session.rollback()
        page = repo.browse("raw_telemetry", {"campaign_id": c.id, "sensor_id": "battery_temp", "page": 2,
                                             "page_size": 50})
        assert page["total"] == 200 and len(page["records"]) == 50 and page["pages"] == 4
        assert all(r["sensor_id"] == "battery_temp" for r in page["records"])


def test_campaign_isolation(app, limits_cfg):
    with app.app_context():
        c1, c2 = create_campaign("a", "healthy", 1), create_campaign("b", "healthy", 2)
        arch.store_raw_batch(c1, "baseline", _raw(limits_cfg, seed=1), "synthetic", "ground", 1, 1.0)
        arch.store_raw_batch(c2, "baseline", _raw(limits_cfg, n=100, seed=2), "synthetic", "ground", 2, 1.0)
        db.session.commit()
        assert repo.browse("raw_telemetry", {"campaign_id": c1.id})["total"] == 2200
        assert repo.browse("raw_telemetry", {"campaign_id": c2.id})["total"] == 1100


def test_browse_rejects_unknown_table(app):
    with app.app_context():
        with pytest.raises(KeyError):
            repo.browse("sqlite_master", {})


def test_export_correctness(app, limits_cfg):
    with app.app_context():
        c = create_campaign("exp", "healthy", 1)
        arch.store_raw_batch(c, "baseline", _raw(limits_cfg, n=50), "synthetic", "ground", 1, 1.0)
        db.session.commit()
        data, mime, n = query_export("raw_telemetry", {"campaign_id": c.id, "sensor_id": "obc_temp"}, "csv")
        lines = data.decode().strip().splitlines()
        assert mime == "text/csv" and n == 50 and len(lines) == 51 and lines[0].startswith("id,")


def test_persistence_after_restart_and_backup(tmp_path, limits_cfg):
    s = TestSettings(tmp_path)
    app1 = create_app(s)
    with app1.app_context():
        c = create_campaign("persist", "healthy", 1)
        arch.store_raw_batch(c, "baseline", _raw(limits_cfg, n=20), "synthetic", "ground", 1, 1.0)
        db.session.commit()
        cid = c.id
        bk = backup_database(tmp_path / "backup.db")
        db.session.remove()
        db.engine.dispose()
    app2 = create_app(TestSettings(tmp_path))       # "restart" on the same file
    with app2.app_context():
        assert db.session.get(Campaign, cid).name == "persist"
        assert RawTelemetry.query.filter_by(campaign_id=cid).count() == 220
        db.session.remove()
        db.engine.dispose()
    con = sqlite3.connect(bk)
    assert con.execute("SELECT COUNT(*) FROM raw_telemetry").fetchone()[0] == 220
    con.close()
