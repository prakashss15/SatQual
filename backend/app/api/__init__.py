"""REST API blueprints and shared helpers (consistent JSON envelope: {ok, data} / {ok:false, error})."""
from __future__ import annotations

from flask import Flask, jsonify, request
from pydantic import BaseModel, ValidationError

from app.utils.serialization import jsonable


def ok(data=None, status: int = 200, **meta):
    body = {"ok": True, "data": jsonable(data)}
    if meta:
        body["meta"] = jsonable(meta)
    return jsonify(body), status


def parse_body(model: type[BaseModel]):
    from app import ApiError
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ApiError("Request body must be a JSON object", 400)
    try:
        return model.model_validate(payload)
    except ValidationError as e:
        raise ApiError("Invalid request", 422, [
            {"field": ".".join(str(x) for x in err["loc"]), "message": err["msg"]} for err in e.errors()]) from None


def int_arg(name: str, default=None, lo=None, hi=None):
    from app import ApiError
    v = request.args.get(name)
    if v in (None, ""):
        return default
    try:
        x = int(v)
    except ValueError:
        raise ApiError(f"Query parameter '{name}' must be an integer", 400) from None
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ApiError(f"Query parameter '{name}' must be within [{lo}, {hi}]", 400)
    return x


def register_blueprints(app: Flask):
    from app.api.anomaly_routes import bp as anomalies
    from app.api.campaign_routes import bp as campaigns
    from app.api.database_routes import bp as database
    from app.api.report_routes import bp as reports
    from app.api.satellite_routes import bp as satellites
    from app.api.structural_routes import bp as structural
    from app.api.telemetry_routes import bp as telemetry
    from app.api.vibration_routes import bp as vibration
    for b in (satellites, telemetry, anomalies, structural, vibration, campaigns, database, reports):
        app.register_blueprint(b)
