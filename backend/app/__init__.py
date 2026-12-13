"""SatQual Flask application factory."""
from __future__ import annotations

import logging
import os

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from app.config import BaseSettings
from app.extensions import cors, db, migrate


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400, details=None):
        super().__init__(message)
        self.message, self.status, self.details = message, status, details


def create_app(settings=None, init_db: bool = True) -> Flask:
    app = Flask(__name__)
    app.config.from_object(settings or BaseSettings())
    logging.basicConfig(level=os.getenv("SATQUAL_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from app.database import models  # noqa: F401  (register models with SQLAlchemy metadata)
    db.init_app(app)
    migrate.init_app(app, db, directory=str(os.path.join(os.path.dirname(os.path.dirname(__file__)), "migrations")),
                     render_as_batch=True)
    cors.init_app(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})

    from app.api import register_blueprints
    register_blueprints(app)

    @app.errorhandler(ApiError)
    def _api_error(e: ApiError):
        return jsonify({"ok": False, "error": e.message, "details": e.details}), e.status

    @app.errorhandler(HTTPException)
    def _http_error(e: HTTPException):
        return jsonify({"ok": False, "error": e.description, "status": e.code}), e.code

    @app.errorhandler(Exception)
    def _unhandled(e: Exception):
        app.logger.exception("Unhandled error")
        db.session.rollback()
        return jsonify({"ok": False, "error": f"Internal error: {type(e).__name__}: {e}"}), 500

    from app.database.initialization import ensure_directories, mark_interrupted_jobs, seed_reference_data
    ensure_directories(app)
    if init_db:
        with app.app_context():
            if app.config.get("TESTING"):
                db.create_all()
            else:
                _upgrade_or_create(app)
            seed_reference_data()
            n = mark_interrupted_jobs()
            if n:
                app.logger.warning("Marked %d campaign(s) INTERRUPTED after restart", n)
    return app


def _upgrade_or_create(app):
    """Apply Alembic migrations (the supported path). Falls back to create_all only if no migrations exist."""
    from flask_migrate import upgrade
    mig = os.path.join(os.path.dirname(os.path.dirname(__file__)), "migrations", "versions")
    if os.path.isdir(mig) and any(f.endswith(".py") for f in os.listdir(mig)):
        upgrade()
    else:
        app.logger.warning("No migration scripts found; creating schema with create_all()")
        db.create_all()
