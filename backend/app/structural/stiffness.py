"""Cross-section properties, stiffness and the analytical (Level 1) SDOF model.

Structural representation (stated assumption): the four corner rails form the load path of a cantilever clamped at
the base (z = 0). End and internal plates act as rigid diaphragms that enforce FULL COMPOSITE ACTION of the rail
group (plane sections remain plane). This is an UPPER BOUND on bending stiffness; the non-composite lower bound
(each rail bending about its own axis) is reported alongside it.

  A   = 4 a^2                                   I_y = 4 (a^4/12 + a^2 d_x^2),   d_x = w/2 - a/2
  k_axial = E A / L                             k_tip = 3 E I / L^3   (cantilever, tip load)
  Rayleigh SDOF with the static tip-load shape  psi(xi) = (3 xi^2 - xi^3)/2,   xi = z/L
     k* = int EI psi''^2 dz = 3EI/L^3,          m* = sum m_i psi(z_i)^2 + mu_rail * L * 33/140
  fn = sqrt(k*/m*)/(2 pi),  c = 2 zeta sqrt(k* m*),  fd = fn sqrt(1 - zeta^2)
Axial SDOF: psi = z/L, k* = EA/L, m* = sum m_i (z_i/L)^2 + mu L / 3.
Omitted effects: joint/fastener flexibility, shear deformation, local panel modes, stress concentrations.
"""
from __future__ import annotations

import math

import numpy as np

from app.utils.calc import CalcLog, fmt


def section_properties(cfg: dict) -> dict:
    g = cfg["geometry"]
    a, w, d, L = g["rail"]["side_m"], g["width_m"], g["depth_m"], g["height_m"]
    E = cfg["material"]["youngs_modulus_pa"]
    nu = cfg["material"]["poissons_ratio"]
    dx, dy = w / 2 - a / 2, d / 2 - a / 2
    A = 4 * a * a
    I_own = a ** 4 / 12
    Iy = 4 * (I_own + a * a * dx * dx)   # bending in X-Z plane (about Y)
    Ix = 4 * (I_own + a * a * dy * dy)   # bending in Y-Z plane (about X)
    J = Ix + Iy                            # polar moment of the rail group (upper-bound torsion assumption)
    G = E / (2 * (1 + nu))
    return {"a": a, "w": w, "d": d, "L": L, "E": E, "G": G, "nu": nu, "dx": dx, "dy": dy, "A": A,
            "I_own": I_own, "Iy": Iy, "Ix": Ix, "J": J, "I_noncomposite": 4 * I_own,
            "c_x": w / 2, "c_y": d / 2}


def _psi_bend(xi):
    return (3 * xi ** 2 - xi ** 3) / 2


def compute_stiffness(cfg: dict, mass: dict, stiffness_factor: float = 1.0, damping_ratio: float | None = None) -> dict:
    sp = section_properties(cfg)
    E = sp["E"] * stiffness_factor
    L, A, Iy, Ix = sp["L"], sp["A"], sp["Iy"], sp["Ix"]
    zeta = cfg["damping"]["modal_damping_ratio"] if damping_ratio is None else damping_ratio
    log = CalcLog()
    sf_note = "" if stiffness_factor == 1 else f"E scaled by hypothetical stiffness factor {stiffness_factor:g}"

    log.add("section", "Rail cross-section area (total, 4 rails)", "A", "A = 4 a^2", f"4 x ({fmt(sp['a'])})^2",
            A, "m^2")
    log.add("section", "Second moment of area about Y (composite)", "I_y", "I_y = 4 (a^4/12 + a^2 d_x^2)",
            f"4 x ({fmt(sp['a'])}^4/12 + {fmt(sp['a'])}^2 x {fmt(sp['dx'])}^2)", Iy, "m^4",
            "Full composite action through rigid plate diaphragms (upper bound)")
    log.add("section", "Second moment of area about X (composite)", "I_x", "I_x = 4 (a^4/12 + a^2 d_y^2)",
            f"4 x ({fmt(sp['a'])}^4/12 + {fmt(sp['a'])}^2 x {fmt(sp['dy'])}^2)", Ix, "m^4")
    log.add("section", "Second moment of area, non-composite lower bound", "I_nc", "I_nc = 4 a^4 / 12",
            f"4 x {fmt(sp['a'])}^4 / 12", sp["I_noncomposite"], "m^4", "Rails bending independently")
    log.add("section", "Polar moment of rail group", "J", "J = I_x + I_y", f"{fmt(Ix)} + {fmt(Iy)}", sp["J"], "m^4",
            "Upper-bound torsion assumption (no warping, rigid diaphragms)")

    k_ax = log.add("stiffness", "Axial stiffness", "k_ax", "k = E A / L", f"{fmt(E)} x {fmt(A)} / {fmt(L)}",
                   E * A / L, "N/m", sf_note)
    k_tip_x = log.add("stiffness", "Lateral tip stiffness (X)", "k_x", "k = 3 E I_y / L^3",
                      f"3 x {fmt(E)} x {fmt(Iy)} / {fmt(L)}^3", 3 * E * Iy / L ** 3, "N/m",
                      "Clamped-free cantilever, tip load")
    k_tip_y = log.add("stiffness", "Lateral tip stiffness (Y)", "k_y", "k = 3 E I_x / L^3",
                      f"3 x {fmt(E)} x {fmt(Ix)} / {fmt(L)}^3", 3 * E * Ix / L ** 3, "N/m")
    log.add("stiffness", "Bending stiffness EI_y", "EI_y", "EI_y = E I_y", f"{fmt(E)} x {fmt(Iy)}", E * Iy, "N m^2")
    log.add("stiffness", "Torsional stiffness GJ/L", "k_t", "k_t = G J / L",
            f"{fmt(sp['G'] * stiffness_factor)} x {fmt(sp['J'])} / {fmt(L)}", sp["G"] * stiffness_factor * sp["J"] / L,
            "N m/rad")
    h_cg = mass["cg_m"][2]
    k_cg = log.add("stiffness", "Equivalent lateral stiffness at CG height", "k_cg", "k = 3 E I_y / h_cg^3",
                   f"3 x {fmt(E)} x {fmt(Iy)} / {fmt(h_cg)}^3", 3 * E * Iy / h_cg ** 3, "N/m",
                   "Load applied at CG height of clamped cantilever")

    # ---- Rayleigh generalised mass (rails distributed, everything else lumped at its centre height)
    rail_mass = sum(p["mass_kg"] for p in mass["parts"] if p["kind"] == "rail")
    mu = rail_mass / L
    lumped = [(p["mass_kg"], p["center_m"][2]) for p in mass["parts"] if p["kind"] != "rail"]
    m_gen_lat = sum(m * _psi_bend(z / L) ** 2 for m, z in lumped) + mu * L * 33 / 140
    m_gen_ax = sum(m * (z / L) ** 2 for m, z in lumped) + mu * L / 3
    log.add("sdof", "Generalised mass, lateral (Rayleigh)", "m*_lat",
            "m* = sum m_i psi(z_i)^2 + mu L 33/140,  psi = (3xi^2 - xi^3)/2",
            f"lumped {fmt(m_gen_lat - mu * L * 33 / 140)} + rails {fmt(mu * L * 33 / 140)}", m_gen_lat, "kg",
            "Static tip-load deflection shape used as assumed mode")
    log.add("sdof", "Generalised mass, axial", "m*_ax", "m* = sum m_i (z_i/L)^2 + mu L / 3",
            f"lumped {fmt(m_gen_ax - mu * L / 3)} + rails {fmt(mu * L / 3)}", m_gen_ax, "kg")

    def sdof(k, m, label):
        wn = math.sqrt(k / m)
        fn = wn / (2 * math.pi)
        c = 2 * zeta * math.sqrt(k * m)
        fd = fn * math.sqrt(1 - zeta ** 2)
        log.add("sdof", f"Natural frequency ({label})", "f_n", "f_n = sqrt(k/m) / (2 pi)",
                f"sqrt({fmt(k)} / {fmt(m)}) / (2 pi)", fn, "Hz")
        log.add("sdof", f"Damping coefficient ({label})", "c", "c = 2 zeta sqrt(k m)",
                f"2 x {zeta:g} x sqrt({fmt(k)} x {fmt(m)})", c, "N s/m")
        log.add("sdof", f"Damped natural frequency ({label})", "f_d", "f_d = f_n sqrt(1 - zeta^2)",
                f"{fmt(fn)} x sqrt(1 - {zeta:g}^2)", fd, "Hz")
        return {"k_N_m": k, "m_kg": m, "fn_hz": fn, "fd_hz": fd, "c_Ns_m": c, "zeta": zeta}

    sdof_x = sdof(k_tip_x, m_gen_lat, "lateral X")
    m_gen_lat_y = m_gen_lat  # identical mass distribution in Y
    sdof_y = sdof(k_tip_y, m_gen_lat_y, "lateral Y")
    sdof_z = sdof(k_ax, m_gen_ax, "axial Z")

    return {
        "section": sp, "stiffness_factor": stiffness_factor, "damping_ratio": zeta,
        "E_effective_pa": E, "k_axial_N_m": k_ax, "k_tip_x_N_m": k_tip_x, "k_tip_y_N_m": k_tip_y,
        "k_cg_N_m": k_cg, "EI_y_Nm2": E * Iy, "EI_x_Nm2": E * Ix, "EA_N": E * A,
        "rail_mass_per_length_kg_m": mu,
        "sdof": {"X": sdof_x, "Y": sdof_y, "Z": sdof_z},
        "calculations": log.as_list(),
    }


def static_tip_load_shape(z: np.ndarray, L: float) -> np.ndarray:
    return _psi_bend(np.asarray(z) / L)
