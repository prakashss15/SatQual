"""Equivalent quasi-static stress, displacement, factor and margin of safety.

Loads: F_lat = m_tot g0 n_lat applied at the CG height; F_ax = m_tot g0 n_ax.
  Base bending moment        M = F_lat h_cg
  Bending stress (corner)    sigma_b = M c / I,  c = w/2 (outer fibre of corner rail)
  Axial stress               sigma_a = F_ax / A
  Combined (conservative)    sigma = sigma_a + sigma_b  (linear superposition at the most loaded corner rail)
  Factor of safety           FoS = sigma_allow / sigma
  Margin of safety           MoS = sigma_allow / (FoS_req * sigma) - 1
  Displacement at CG height  delta = F h^3 / (3 E I);   at tip delta_tip = F h^2 (3L - h) / (6 E I)

This is an EQUIVALENT-STATIC analysis; it is NOT a random-vibration stress analysis and ignores stress concentrations,
fastener/joint behaviour and local panel modes.
"""
from __future__ import annotations

from app.config import G0
from app.utils.calc import CalcLog, fmt


def compute_stress(cfg: dict, mass: dict, stiff: dict, fos_required: float = 1.25) -> dict:
    sp = stiff["section"]
    E = stiff["E_effective_pa"]
    loads = cfg["static_loads"]
    n_lat, n_ax = float(loads["lateral_g"]), float(loads["axial_g"])
    m = mass["total_mass_kg"]
    h = mass["cg_m"][2]
    L = sp["L"]
    sy = cfg["material"]["yield_strength_pa"]
    log = CalcLog()
    src = loads.get("source", "Educational assumption")

    F_lat = log.add("stress", "Equivalent lateral load", "F_lat", "F = m g0 n_lat",
                    f"{fmt(m)} x {G0} x {n_lat:g}", m * G0 * n_lat, "N", f"n_lat = {n_lat:g} g ({src})")
    F_ax = log.add("stress", "Equivalent axial load", "F_ax", "F = m g0 n_ax",
                   f"{fmt(m)} x {G0} x {n_ax:g}", m * G0 * n_ax, "N", f"n_ax = {n_ax:g} g ({src})")
    M = log.add("stress", "Base bending moment", "M", "M = F_lat h_cg", f"{fmt(F_lat)} x {fmt(h)}", F_lat * h, "N m")
    I = min(sp["Iy"], sp["Ix"])
    c = sp["c_x"] if sp["Iy"] <= sp["Ix"] else sp["c_y"]
    s_b = log.add("stress", "Bending stress (corner rail)", "sigma_b", "sigma = M c / I",
                  f"{fmt(M)} x {fmt(c)} / {fmt(I)}", M * c / I, "Pa", "Euler-Bernoulli, composite section")
    s_a = log.add("stress", "Axial stress", "sigma_a", "sigma = F_ax / A", f"{fmt(F_ax)} / {fmt(sp['A'])}",
                  F_ax / sp["A"], "Pa", "Load shared equally by four rails")
    s = log.add("stress", "Combined stress", "sigma", "sigma = sigma_a + sigma_b", f"{fmt(s_a)} + {fmt(s_b)}",
                s_a + s_b, "Pa", "Simultaneous lateral + axial (conservative superposition)")
    fos = log.add("stress", "Factor of safety on yield", "FoS", "FoS = sigma_y / sigma", f"{fmt(sy)} / {fmt(s)}",
                  sy / s, "-")
    mos = log.add("stress", "Margin of safety", "MoS", "MoS = sigma_y / (FoS_req sigma) - 1",
                  f"{fmt(sy)} / ({fos_required:g} x {fmt(s)}) - 1", sy / (fos_required * s) - 1, "-",
                  f"FoS_req = {fos_required:g} (from qualification profile)")
    d_cg = log.add("displacement", "Lateral static displacement at CG height", "delta_cg", "delta = F h^3 / (3 E I)",
                   f"{fmt(F_lat)} x {fmt(h)}^3 / (3 x {fmt(E)} x {fmt(I)})", F_lat * h ** 3 / (3 * E * I), "m")
    d_tip = log.add("displacement", "Lateral static displacement at tip", "delta_tip",
                    "delta = F h^2 (3L - h) / (6 E I)",
                    f"{fmt(F_lat)} x {fmt(h)}^2 x (3 x {fmt(L)} - {fmt(h)}) / (6 x {fmt(E)} x {fmt(I)})",
                    F_lat * h ** 2 * (3 * L - h) / (6 * E * I), "m")
    d_ax = log.add("displacement", "Axial static displacement at CG height", "delta_ax", "delta = F h / (E A)",
                   f"{fmt(F_ax)} x {fmt(h)} / ({fmt(E)} x {fmt(sp['A'])})", F_ax * h / (E * sp["A"]), "m")
    return {
        "lateral_load_N": F_lat, "axial_load_N": F_ax, "base_moment_Nm": M, "bending_stress_pa": s_b,
        "axial_stress_pa": s_a, "combined_stress_pa": s, "yield_strength_pa": sy, "factor_of_safety": fos,
        "margin_of_safety": mos, "fos_required": fos_required, "static_disp_cg_m": d_cg, "static_disp_tip_m": d_tip,
        "static_disp_axial_m": d_ax, "load_factors_g": {"lateral": n_lat, "axial": n_ax},
        "calculations": log.as_list(),
        "omitted_effects": ["Joint and fastener flexibility", "Stress concentrations at holes and corners",
                            "Shear deformation and shear-lag in the rail group", "Local plate / panel modes",
                            "Dynamic (random-vibration) stress"],
    }
