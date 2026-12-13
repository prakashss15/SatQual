"""Parametric 3U structure: rails, end plates, internal plates and configured components.

The SAME part list feeds mass properties, stiffness, the beam model and the 3D visualisation.
Overlap is avoided by construction for structural parts:
  * rails run the full height at the four corners;
  * end plates span the full envelope MINUS the four rail-corner squares;
  * internal plates fit between the rails: (width - 2a) x (depth - 2a).
"""
from __future__ import annotations

import numpy as np

TOL = 1e-9


def _box(pid, name, kind, subsystem, center, size, structural, color, volume=None, mass=None, overlap_check=True,
         note=""):
    size = [float(s) for s in size]
    return {
        "id": pid, "name": name, "kind": kind, "subsystem": subsystem, "structural": structural,
        "center_m": [float(c) for c in center], "size_m": size,
        "volume_m3": float(volume if volume is not None else np.prod(size)),
        "mass_kg": None if mass is None else float(mass), "color": color, "overlap_check": overlap_check,
        "note": note,
    }


def build_geometry(cfg: dict) -> dict:
    g = cfg["geometry"]
    w, d, h = g["width_m"], g["depth_m"], g["height_m"]
    a = g["rail"]["side_m"]
    t_end = g["end_plate_thickness_m"]
    ip = g["internal_plates"]
    parts: list[dict] = []

    for i, (sx, sy) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)], start=1):
        parts.append(_box(f"rail_{i}", f"Rail {i}", "rail", "STRUCTURE",
                          [sx * (w / 2 - a / 2), sy * (d / 2 - a / 2), h / 2], [a, a, h], True, "#94a3b8",
                          note="Solid square section, full height"))
    plate_area = w * d - 4 * a * a
    parts.append(_box("plate_bottom", "Bottom mounting plate", "end_plate", "STRUCTURE", [0, 0, t_end / 2],
                      [w, d, t_end], True, "#cbd5e1", volume=plate_area * t_end,
                      note="Envelope area minus four rail corner cut-outs"))
    parts.append(_box("plate_top", "Top mounting plate", "end_plate", "STRUCTURE", [0, 0, h - t_end / 2],
                      [w, d, t_end], True, "#cbd5e1", volume=plate_area * t_end,
                      note="Envelope area minus four rail corner cut-outs"))
    for i, z in enumerate(ip["z_positions_m"], start=1):
        parts.append(_box(f"plate_int_{i}", f"Internal mounting plate {i}", "internal_plate", "STRUCTURE",
                          [0, 0, z], [w - 2 * a, d - 2 * a, ip["thickness_m"]], True, "#e2e8f0",
                          note="Fits between rails"))
    for c in cfg["components"]:
        parts.append(_box(c["id"], c["name"], "component", c["subsystem"], c["center_m"], c["size_m"], False,
                          c.get("color", "#38bdf8"), mass=c["mass_kg"], overlap_check=c.get("overlap_check", True),
                          note=c.get("note", "")))

    warnings = fit_warnings(parts, w, d, h)
    return {
        "envelope_m": [w, d, h], "rail_side_m": a, "parts": parts, "warnings": warnings,
        "sensor_locations": cfg.get("sensor_locations", {}),
        "note": "Simplified parametric geometry for analytical calculations and visualisation; not a CAD or FE model.",
    }


def _bounds(p):
    c, s = np.array(p["center_m"]), np.array(p["size_m"])
    return c - s / 2, c + s / 2


def _overlap_volume(p, q) -> float:
    lo1, hi1 = _bounds(p)
    lo2, hi2 = _bounds(q)
    ext = np.minimum(hi1, hi2) - np.maximum(lo1, lo2)
    return float(np.prod(ext)) if np.all(ext > TOL) else 0.0


def fit_warnings(parts: list[dict], w: float, d: float, h: float) -> list[str]:
    out = []
    env_lo, env_hi = np.array([-w / 2, -d / 2, 0.0]), np.array([w / 2, d / 2, h])
    for p in parts:
        lo, hi = _bounds(p)
        if np.any(lo < env_lo - TOL) or np.any(hi > env_hi + TOL):
            out.append(f"{p['name']} extends outside the {w*1e3:.0f} x {d*1e3:.0f} x {h*1e3:.0f} mm envelope")
    comps = [p for p in parts if p["kind"] == "component" and p["overlap_check"]]
    struct = [p for p in parts if p["structural"]]
    for i, p in enumerate(comps):
        for q in comps[i + 1:] + struct:
            v = _overlap_volume(p, q)
            if v > 1e-12:
                out.append(f"{p['name']} overlaps {q['name']} ({v*1e9:.0f} mm^3)")
    return out
