"""Component masses, mass budget, centre of gravity and inertia tensor about the CG.

m = rho * V (structural parts)        CG = sum(m_i r_i) / sum(m_i)
Box inertia about own centroid:  Ixx = m (b^2 + c^2) / 12, ...
Parallel-axis theorem:           I_CG = I_c + m (|d|^2 E - d d^T),  d = r_i - r_CG
"""
from __future__ import annotations

import numpy as np

from app.utils.calc import CalcLog, fmt


def compute_mass_properties(cfg: dict, geometry: dict) -> dict:
    rho = cfg["material"]["density_kg_m3"]
    log = CalcLog()
    parts = []
    for p in geometry["parts"]:
        q = dict(p)
        if p["structural"]:
            q["mass_kg"] = rho * p["volume_m3"]
            q["mass_source"] = "density x volume"
        else:
            q["mass_source"] = "configured budget value"
        q["effective_density_kg_m3"] = q["mass_kg"] / q["volume_m3"]
        parts.append(q)

    m = np.array([p["mass_kg"] for p in parts])
    r = np.array([p["center_m"] for p in parts])
    s = np.array([p["size_m"] for p in parts])
    total = float(m.sum())
    structural = float(sum(p["mass_kg"] for p in parts if p["structural"]))
    electronics = float(sum(p["mass_kg"] for p in parts
                            if not p["structural"] and p["subsystem"] not in ("STRUCTURE",)))
    other = total - structural - electronics
    cg = (m[:, None] * r).sum(axis=0) / total

    inertia = np.zeros((3, 3))
    for mi, ri, si in zip(m, r, s):
        sq = si ** 2
        own = np.diag(mi * np.array([sq[1] + sq[2], sq[0] + sq[2], sq[0] + sq[1]]) / 12.0)
        dvec = ri - cg
        inertia += own + mi * (dvec @ dvec * np.eye(3) - np.outer(dvec, dvec))

    target = float(cfg["satellite"]["target_mass_kg"])

    # ---- traceable records
    rail = next(p for p in parts if p["kind"] == "rail")
    a = rail["size_m"][0]
    log.add("mass", "Rail volume (each)", "V_rail", "V = a^2 * L",
            f"V = ({fmt(a)} m)^2 x {fmt(rail['size_m'][2])} m", rail["volume_m3"], "m^3", "Solid square section")
    log.add("mass", "Rail mass (each)", "m_rail", "m = rho * V",
            f"m = {fmt(rho)} kg/m^3 x {fmt(rail['volume_m3'])} m^3", rail["mass_kg"], "kg")
    ep = next(p for p in parts if p["kind"] == "end_plate")
    w, d = geometry["envelope_m"][:2]
    log.add("mass", "End plate volume (each)", "V_ep", "V = (w*d - 4a^2) * t",
            f"V = ({fmt(w)} x {fmt(d)} - 4 x {fmt(a)}^2) x {fmt(ep['size_m'][2])}", ep["volume_m3"], "m^3",
            "Corner cut-outs avoid double counting rail volume")
    log.add("mass", "End plate mass (each)", "m_ep", "m = rho * V",
            f"m = {fmt(rho)} x {fmt(ep['volume_m3'])}", ep["mass_kg"], "kg")
    for p in parts:
        if p["kind"] == "internal_plate":
            log.add("mass", f"{p['name']} mass", "m_ip", "m = rho * (w-2a)(d-2a) * t",
                    f"m = {fmt(rho)} x {fmt(p['size_m'][0])} x {fmt(p['size_m'][1])} x {fmt(p['size_m'][2])}",
                    p["mass_kg"], "kg")
            break
    log.add("mass", "Total structural mass", "m_struct", "sum of rail and plate masses",
            " + ".join(fmt(p["mass_kg"], 4) for p in parts if p["structural"]), structural, "kg")
    log.add("mass", "Total satellite mass", "m_tot", "m_tot = sum(m_i)",
            f"structure {fmt(structural)} + components {fmt(total - structural)}", total, "kg")
    log.add("mass", "Structural mass fraction", "f_s", "f_s = m_struct / m_tot",
            f"{fmt(structural)} / {fmt(total)}", structural / total, "-")
    log.add("mass", "Mass deviation from target", "dm", "dm = 100 (m_tot - m_target) / m_target",
            f"100 x ({fmt(total)} - {fmt(target)}) / {fmt(target)}", 100 * (total - target) / target, "%",
            "Target is a design goal; calculated mass is NOT adjusted to match it")
    for i, ax in enumerate("XYZ"):
        num = float((m * r[:, i]).sum())
        log.add("cg", f"Centre of gravity {ax}", f"CG_{ax}", f"CG_{ax} = sum(m_i {ax.lower()}_i) / sum(m_i)",
                f"{fmt(num)} kg m / {fmt(total)} kg", cg[i], "m")
    for i, ax in enumerate("XYZ"):
        log.add("inertia", f"Moment of inertia I{ax.lower()}{ax.lower()} about CG", f"I_{ax}{ax}",
                "sum[ I_own + m (|d|^2 - d_k^2) ]  (box + parallel axis)",
                f"{len(parts)} parts summed", inertia[i, i], "kg m^2", "Each part treated as a homogeneous box")

    budget = [
        {"id": p["id"], "name": p["name"], "kind": p["kind"], "subsystem": p["subsystem"],
         "structural": p["structural"], "mass_kg": p["mass_kg"], "volume_m3": p["volume_m3"],
         "mass_source": p["mass_source"], "center_m": p["center_m"], "size_m": p["size_m"],
         "mass_fraction": p["mass_kg"] / total}
        for p in parts
    ]
    return {
        "parts": parts, "budget": budget, "total_mass_kg": total, "structural_mass_kg": structural,
        "electronics_mass_kg": electronics, "other_mass_kg": other, "structural_fraction": structural / total,
        "target_mass_kg": target, "mass_deviation_pct": 100 * (total - target) / target,
        "cg_m": cg.tolist(), "inertia_kgm2": inertia.tolist(), "calculations": log.as_list(),
    }
