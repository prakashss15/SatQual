"""Member 3 structural endpoints: geometry, mass / stiffness / stress calculations, modal analysis.

These endpoints compute and return results for interactive exploration. Archiving to the database happens when a
qualification campaign is run (see campaign_routes.py).
"""
from flask import Blueprint, current_app
from pydantic import BaseModel, Field

from app import ApiError
from app.api import ok, parse_body
from app.config import deep_merge, load_qualification_profile, load_satellite_config, validate_satellite
from app.services.engineering import structural_bundle
from app.structural.modal_analysis import public

bp = Blueprint("structural", __name__, url_prefix="/api/structural")


class StructuralIn(BaseModel):
    overrides: dict = Field(default_factory=dict)     # optional changes to satellite.yaml (e.g. material, rail size)
    stiffness_factor: float = Field(default=1.0, ge=0.05, le=1.5)
    damping_ratio: float | None = Field(default=None, gt=0, lt=0.5)


def _bundle(body: StructuralIn) -> dict:
    cfg_dir = current_app.config["CONFIG_DIR"]
    try:
        cfg = validate_satellite(deep_merge(load_satellite_config(cfg_dir), body.overrides))
        return structural_bundle(cfg, load_qualification_profile(cfg_dir), body.stiffness_factor, body.damping_ratio)
    except ValueError as e:
        raise ApiError(f"Invalid structural input: {e}", 422) from None


@bp.get("/geometry")
def geometry():
    """Geometry + masses + CG for the 3D view (same part list used by the calculations)."""
    b = _bundle(StructuralIn())
    m = b["mass"]
    return ok({"envelope_m": b["geometry"]["envelope_m"], "parts": m["parts"], "cg_m": m["cg_m"],
               "total_mass_kg": m["total_mass_kg"], "warnings": b["geometry"]["warnings"],
               "sensor_locations": b["geometry"]["sensor_locations"], "note": b["geometry"]["note"]})


@bp.post("/calculate")
def calculate():
    b = _bundle(parse_body(StructuralIn))
    return ok({"geometry_warnings": b["geometry"]["warnings"], "mass": b["mass"],
               "stiffness": b["stiffness"], "stress": b["stress"]})


@bp.post("/modal")
def modal():
    b = _bundle(parse_body(StructuralIn))
    return ok(public(b["modal"]))
