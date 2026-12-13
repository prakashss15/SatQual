"""Shared fixtures: every test app uses its own temporary SQLite database and storage folders."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.config import TestSettings, load_qualification_profile, load_satellite_config, load_sensor_limits  # noqa: E402
from app.extensions import db  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    app = create_app(TestSettings(tmp_path))
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture(scope="session")
def sat_cfg():
    return load_satellite_config()


@pytest.fixture(scope="session")
def limits_cfg():
    return load_sensor_limits()


@pytest.fixture(scope="session")
def profile():
    return load_qualification_profile()
