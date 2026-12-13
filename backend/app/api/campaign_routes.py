"""Qualification campaigns: create, run in background, poll status, read results and comparison."""
from typing import Literal

import numpy as np
import pandas as pd
from flask import Blueprint, current_app, request
from pydantic import BaseModel, Field

from app import ApiError
from app.api import ok, parse_body
from app.database import repositories as repo
from app.database.archive_service import abs_path
from app.database.models import Campaign, ModalResult, QualificationResult, ReportMetadata
from app.services.campaign_service import STAGES, create_campaign
from app.services.simulation_manager import submit_campaign
from app.utils.serialization import downsample_indices

bp = Blueprint("campaigns", __name__, url_prefix="/api/campaigns")


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scenario: Literal["healthy", "degraded"] = "healthy"
    seed: int = Field(default=42, ge=0, le=2 ** 31 - 1)
    telemetry_scenario: Literal["ground", "orbit"] = "ground"
    n_samples: int = Field(default=5000, ge=300, le=20000)   # telemetry samples per phase
    run: bool = True                                           # start immediately


def _get(cid) -> Campaign:
    c = repo.get_campaign(cid)
    if c is None:
        raise ApiError("Campaign not found", 404)
    return c


@bp.post("")
def create():
    b = parse_body(CampaignIn)
    try:
        c = create_campaign(b.name, b.scenario, b.seed,
                            options={"telemetry": {"scenario": b.telemetry_scenario, "n_samples": b.n_samples}})
    except (ValueError, LookupError) as e:
        raise ApiError(str(e), 422) from None
    if b.run:
        _submit(c.id)
    return ok(c.to_dict(), 201)


def _submit(cid):
    try:
        submit_campaign(current_app._get_current_object(), cid)
    except OverflowError as e:
        raise ApiError(str(e), 429) from None
    except (RuntimeError, LookupError) as e:
        raise ApiError(str(e), 409) from None


@bp.get("")
def list_campaigns():
    q = Campaign.query
    for k in ("kind", "status", "scenario"):
        if request.args.get(k):
            q = q.filter(getattr(Campaign, k) == request.args[k])
    return ok([c.to_dict() for c in q.order_by(Campaign.id.desc()).limit(200)])


@bp.get("/stages")
def stage_names():
    return ok(STAGES)


@bp.get("/compare")
def compare():
    try:
        ids = [int(x) for x in (request.args.get("ids") or "").split(",") if x.strip()]
    except ValueError:
        raise ApiError("ids must be a comma-separated list of integers", 400) from None
    if not ids:
        ids = [c.id for c in Campaign.query.filter_by(kind="qualification", status="COMPLETED")
               .order_by(Campaign.id.desc()).limit(6)]
    return ok(repo.compare_campaigns(ids))


@bp.get("/<cid>")
def get_one(cid):
    return ok(_get(cid).to_dict(full=True))


@bp.post("/<cid>/run")
def run(cid):
    c = _get(cid)
    if c.kind != "qualification":
        raise ApiError("Only qualification campaigns can be run", 409)
    _submit(c.id)
    return ok(c.to_dict(), 202)


@bp.get("/<cid>/status")
def status(cid):
    c = _get(cid)
    return ok({**c.to_dict(), "stages": [s.to_dict() for s in c.stages]})


@bp.get("/<cid>/results")
def results(cid):
    c = _get(cid)
    if c.status != "COMPLETED":
        raise ApiError(f"Campaign status is {c.status}; results are available after completion", 409)
    models = repo.structural_models(c.id)
    modal = {m.label: [{"mode": r.mode_number, "frequency_hz": r.frequency_hz, "mode_type": r.mode_type,
                        "eff_mass_frac": [r.eff_mass_frac_x, r.eff_mass_frac_y, r.eff_mass_frac_z],
                        "residual": r.residual, "shape": r.shape}
                       for r in ModalResult.query.filter_by(structural_model_id=m.id).order_by(ModalResult.mode_number)]
             for m in models}
    z = None
    if models:
        n = models[0].n_elements
        h = (c.satellite_snapshot or {}).get("geometry", {}).get("height_m", 0.3)
        z = list(np.linspace(0, h, n + 1))
    return ok({"campaign": c.to_dict(full=True), "stages": [s.to_dict() for s in c.stages],
               "qualification": [q.to_dict() for q in QualificationResult.query.filter_by(campaign_id=c.id)
                                 .order_by(QualificationResult.criterion_id)],
               "modal": modal, "z_m": z,
               "artifacts": [a.to_dict() for a in ReportMetadata.query.filter_by(campaign_id=c.id).order_by(ReportMetadata.id)]})


# Datasets a chart may request: artifact key -> columns (read from the campaign's generated CSV files)
SERIES = {
    "sine_sweep": None, "psd_results": None, "fft_spectrum": None, "free_vibration": None,
    "modal_frequencies": None, "pre_post_comparison": None, "random_vibration": None,
}


@bp.get("/<cid>/series/<key>")
def dataset_series(cid, key):
    """Return a (downsampled) dataset of a completed campaign for plotting."""
    c = _get(cid)
    if key not in SERIES:
        raise ApiError(f"Unknown series '{key}'. Allowed: {sorted(SERIES)}", 404)
    art = ReportMetadata.query.filter_by(campaign_id=c.id, artifact_key=key).first()
    if art is None:
        raise ApiError("Dataset not generated for this campaign", 404)
    df = pd.read_csv(abs_path(art.file_path))
    idx = downsample_indices(len(df), int(request.args.get("max_points", 3000)))
    df = df.iloc[idx]
    return ok({"key": key, "rows_total": art.record_count, "rows_returned": len(df),
               "columns": {col: df[col].where(df[col].notna(), None).tolist() for col in df.columns}})
