"""Anomaly detection, anomaly history and evaluation metrics."""
from __future__ import annotations

from flask import Blueprint, current_app, request
from pydantic import BaseModel

from app import ApiError
from app.api import int_arg, ok, parse_body
from app.database import repositories as repo
from app.services.telemetry_service import phases_of, reanalyse

bp = Blueprint("anomalies", __name__, url_prefix="/api/anomalies")


class DetectIn(BaseModel):
    campaign_id: int
    phase: str | None = None


@bp.post("/detect")
def detect():
    body = parse_body(DetectIn)
    c = repo.get_campaign(body.campaign_id)
    if c is None:
        raise ApiError("Campaign not found", 404)
    phases = [body.phase] if body.phase else phases_of(c.id)
    if not phases:
        raise ApiError("Campaign has no telemetry", 404)
    out = {}
    for ph in phases:
        try:
            res = reanalyse(c, ph, current_app.config["CONFIG_DIR"], store_processed=False, store_detection=True)
        except LookupError as e:
            raise ApiError(str(e), 404) from None
        by = {}
        for e in res["events"]:
            by.setdefault(e["method"], {"WARNING": 0, "CRITICAL": 0})[e["severity"]] += 1
        out[ph] = {"events": len(res["events"]), "by_method": by, "functional": res["functional"],
                   "evaluation": res["evaluation"], "isolation_forest": res["isolation_info"]}
    return ok({"campaign_id": c.id, "phases": out})


@bp.get("")
def list_anomalies():
    args = dict(request.args)
    if not args.get("campaign_id"):
        latest = repo.latest_campaign(True, None)
        if latest:
            args["campaign_id"] = latest.id
    args.setdefault("order", "asc")
    return ok(repo.browse("anomaly_events", args))


@bp.get("/evaluation")
def evaluation():
    cid = int_arg("campaign_id")
    c = repo.get_campaign(cid) if cid else repo.latest_campaign(True, None)
    if c is None:
        raise ApiError("Campaign not found", 404)
    return ok({"campaign": c.to_dict(), "evaluations": repo.campaign_evaluations(c.id),
               "basis": "per-sample (any sensor) and per-event (tolerance window); null = undefined / unavailable"})
