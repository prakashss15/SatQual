"""Level 2 reduced-order structural model: clamped Euler-Bernoulli beam (rail group) with lumped component masses.

Node DOFs (6): [u_x, s_x = du_x/dz, u_y, s_y = du_y/dz, u_z, r_z]
  * bending X-Z (u_x, s_x) uses E*I_y, bending Y-Z (u_y, s_y) uses E*I_x  -- Hermite cubic elements
  * axial (u_z) uses E*A, torsion (r_z) uses G*J                            -- linear elements
  * rails: consistent element mass matrices; plates and components: lumped masses distributed along their
    z-extent (linear interpolation to nodes) plus rotary / polar inertia
  * fixed base: all 6 DOFs of node 0 removed
Generalised eigenproblem K phi = omega^2 M phi solved with scipy.linalg.eigh (M-orthonormal modes).

Assumption: lateral offsets of component CGs (bending-torsion coupling) are neglected; plates are rigid diaphragms.
This is a REDUCED-ORDER APPROXIMATION, not a validated full 3D finite-element model.
"""
from __future__ import annotations

import numpy as np
from scipy.linalg import cholesky, eigh

NDOF = 6
GROUPS = {"Bending X": [0, 1], "Bending Y": [2, 3], "Axial Z": [4], "Torsion Z": [5]}
DIRECTION_DOF = {"X": 0, "Y": 2, "Z": 4}
CANTILEVER_BETA_L = [1.875104068711961, 4.694091132974175, 7.854757438237613]


def _beam_k(EI, le):
    return EI / le ** 3 * np.array([[12, 6 * le, -12, 6 * le], [6 * le, 4 * le ** 2, -6 * le, 2 * le ** 2],
                                    [-12, -6 * le, 12, -6 * le], [6 * le, 2 * le ** 2, -6 * le, 4 * le ** 2]])


def _beam_m(mu, le):
    return mu * le / 420 * np.array([[156, 22 * le, 54, -13 * le], [22 * le, 4 * le ** 2, 13 * le, -3 * le ** 2],
                                     [54, 13 * le, 156, -22 * le], [-13 * le, -3 * le ** 2, -22 * le, 4 * le ** 2]])


def _bar(k, le):
    return k / le * np.array([[1.0, -1.0], [-1.0, 1.0]])


def _bar_m(mu, le):
    return mu * le / 6 * np.array([[2.0, 1.0], [1.0, 2.0]])


def assemble(cfg: dict, mass: dict, stiff: dict, n_el: int | None = None) -> dict:
    sp = stiff["section"]
    L = sp["L"]
    n_el = n_el or cfg["modal_model"]["n_elements"]
    le = L / n_el
    nn = n_el + 1
    E = stiff["E_effective_pa"]
    G = sp["G"] * stiff["stiffness_factor"]
    rho = cfg["material"]["density_kg_m3"]
    a = sp["a"]
    mu = stiff["rail_mass_per_length_kg_m"]
    mu_polar = 4 * rho * a * a * (sp["dx"] ** 2 + sp["dy"] ** 2 + a * a / 6)  # rail polar mass inertia / length

    K = np.zeros((NDOF * nn, NDOF * nn))
    M = np.zeros_like(K)
    kbx, kby = _beam_k(E * sp["Iy"], le), _beam_k(E * sp["Ix"], le)
    mb = _beam_m(mu, le)
    for e in range(n_el):
        i, j = NDOF * e, NDOF * (e + 1)
        for (d0, d1), kb in (((0, 1), kbx), ((2, 3), kby)):
            idx = [i + d0, i + d1, j + d0, j + d1]
            K[np.ix_(idx, idx)] += kb
            M[np.ix_(idx, idx)] += mb
        idx = [i + 4, j + 4]
        K[np.ix_(idx, idx)] += _bar(E * sp["A"], le)
        M[np.ix_(idx, idx)] += _bar_m(mu, le)
        idx = [i + 5, j + 5]
        K[np.ix_(idx, idx)] += _bar(G * sp["J"], le)
        M[np.ix_(idx, idx)] += _bar_m(mu_polar, le)

    lumped_total = 0.0
    for p in mass["parts"]:
        if p["kind"] == "rail":
            continue
        m = p["mass_kg"]
        lumped_total += m
        (cx, cy, cz), (sx, sy, sz) = p["center_m"], p["size_m"]
        z0, z1 = max(0.0, cz - sz / 2), min(L, cz + sz / 2)
        npts = max(1, int(np.ceil((z1 - z0) / le * 4))) if (z1 - z0) > le / 2 else 1
        zs = np.linspace(z0, z1, npts + 2)[1:-1] if npts > 1 else np.array([cz])
        mp = m / len(zs)
        if npts > 1:   # length term represented by the distribution itself
            rot_x, rot_y = mp * sy ** 2 / 12, mp * sx ** 2 / 12
        else:
            rot_x, rot_y = mp * (sy ** 2 + sz ** 2) / 12, mp * (sx ** 2 + sz ** 2) / 12
        polar = mp * ((sx ** 2 + sy ** 2) / 12 + cx ** 2 + cy ** 2)
        for z in zs:
            u = np.clip(z / le, 0, n_el)
            k0 = min(int(u), n_el - 1)
            f = u - k0
            for node, w in ((k0, 1 - f), (k0 + 1, f)):
                b = NDOF * node
                for dof, val in ((0, mp), (2, mp), (4, mp), (1, rot_y), (3, rot_x), (5, polar)):
                    M[b + dof, b + dof] += val * w

    free = np.arange(NDOF, NDOF * nn)
    return {"K_full": K, "M_full": M, "free": free, "n_el": n_el, "le": le, "z": np.linspace(0, L, nn),
            "L": L, "lumped_mass_kg": lumped_total, "rail_mass_kg": mu * L}


def matrix_checks(asm: dict) -> dict:
    K, M, free = asm["K_full"], asm["M_full"], asm["free"]
    Kf, Mf = K[np.ix_(free, free)], M[np.ix_(free, free)]
    sym_k = float(np.linalg.norm(Kf - Kf.T) / np.linalg.norm(Kf))
    sym_m = float(np.linalg.norm(Mf - Mf.T) / np.linalg.norm(Mf))
    try:
        cholesky(Mf, lower=True)
        m_pd = True
    except np.linalg.LinAlgError:
        m_pd = False
    try:
        cholesky(Kf, lower=True)
        k_pd = True
    except np.linalg.LinAlgError:
        k_pd = False
    ev = np.linalg.eigvalsh(K)
    rigid = int(np.sum(np.abs(ev) < 1e-9 * np.max(np.abs(ev))))
    return {"K_symmetry_rel_error": sym_k, "M_symmetry_rel_error": sym_m, "M_positive_definite": m_pd,
            "K_constrained_positive_definite": k_pd, "unconstrained_rigid_body_modes": rigid,
            "expected_rigid_body_modes": 6, "constrained_dofs": NDOF, "free_dofs": int(len(free))}


def _grouped_eigh(K: np.ndarray, M: np.ndarray):
    """Solve each decoupled DOF group separately (X bending, Y bending, axial, torsion) and merge by frequency.

    X and Y bending are degenerate for a square section; solving them jointly lets the eigensolver return arbitrary
    X/Y mixtures. Because K and M have no coupling between groups (checked below), solving per group is exact and
    yields pure, unambiguous modes."""
    n = K.shape[0]
    local = np.arange(n) % NDOF
    sets = [np.flatnonzero(np.isin(local, ks)) for ks in GROUPS.values()]
    mask = np.zeros((n, n), dtype=bool)
    for s in sets:
        mask[np.ix_(s, s)] = True
    if np.any(K[~mask]) or np.any(M[~mask]):
        return eigh(K, M)  # coupled model: fall back to the joint solve
    lams, vecs = [], []
    for s in sets:
        lv, pv = eigh(K[np.ix_(s, s)], M[np.ix_(s, s)])
        full = np.zeros((n, len(s)))
        full[s, :] = pv
        lams.append(lv)
        vecs.append(full)
    lam = np.concatenate(lams)
    phi = np.hstack(vecs)
    order = np.argsort(lam, kind="stable")
    return lam[order], phi[:, order]


def solve_modes(cfg: dict, mass: dict, stiff: dict, n_report: int | None = None, response_z: float | None = None) -> dict:
    asm = assemble(cfg, mass, stiff)
    free = asm["free"]
    K, M = asm["K_full"][np.ix_(free, free)], asm["M_full"][np.ix_(free, free)]
    lam, phi = _grouped_eigh(K, M)
    n_report = n_report or cfg["modal_model"]["n_modes_reported"]
    omega = np.sqrt(np.clip(lam, 0, None))
    nfree = len(free)
    nn_free = nfree // NDOF
    r = {d: np.zeros(nfree) for d in DIRECTION_DOF}
    for d, k in DIRECTION_DOF.items():
        r[d][k::NDOF] = 1.0
    total_dir_mass = {d: float(r[d] @ M @ r[d]) for d in r}
    gamma = {d: phi.T @ M @ r[d] for d in r}          # participation factors (M-normalised modes)
    Mphi = M @ phi
    ortho_err = float(np.max(np.abs(phi.T @ Mphi - np.eye(nfree))))

    modes = []
    for j in range(min(n_report, nfree)):
        v = phi[:, j]
        energy = {g: float(sum(v[k::NDOF] @ Mphi[k::NDOF, j] for k in ks)) for g, ks in GROUPS.items()}
        mtype = max(energy, key=energy.get)
        res = float(np.linalg.norm(K @ v - lam[j] * Mphi[:, j]) / np.linalg.norm(K @ v))
        shape = {}
        full = np.zeros(NDOF * (nn_free + 1))
        full[NDOF:] = v
        for name, k in (("ux", 0), ("uy", 2), ("uz", 4), ("rz", 5)):
            shape[name] = full[k::NDOF]
        ref = max(np.max(np.abs(shape[s])) for s in ("ux", "uy", "uz")) or 1.0
        if mtype == "Torsion Z":
            ref = np.max(np.abs(shape["rz"])) or 1.0
        sign = 1.0
        dom = {"Bending X": "ux", "Bending Y": "uy", "Axial Z": "uz", "Torsion Z": "rz"}[mtype]
        if shape[dom][-1] < 0:
            sign = -1.0
        modes.append({
            "mode": j + 1, "frequency_hz": float(omega[j] / (2 * np.pi)), "omega_rad_s": float(omega[j]),
            "eigenvalue": float(lam[j]), "mode_type": mtype, "energy_fraction": energy,
            "participation": {d: float(gamma[d][j]) for d in r},
            "effective_mass_kg": {d: float(gamma[d][j] ** 2) for d in r},
            "effective_mass_fraction": {d: float(gamma[d][j] ** 2 / total_dir_mass[d]) for d in r},
            "residual": res,
            "shape": {k: (sign * s / ref).tolist() for k, s in shape.items()},
        })
    cum = {d: float(sum(gamma[d][: len(modes)] ** 2) / total_dir_mass[d]) for d in r}
    checks = matrix_checks(asm)
    checks.update({"M_orthonormality_max_error": ortho_err, "max_residual": max(m["residual"] for m in modes),
                   "all_frequencies_positive": bool(np.all(lam > 0))})

    z = asm["z"]
    rz = response_z if response_z is not None else z[-1]
    resp_node = int(np.argmin(np.abs(z - rz)))
    first_lat = next((m for m in modes if m["mode_type"].startswith("Bending")), modes[0])
    return {
        "modes": modes, "z_m": z.tolist(), "n_elements": asm["n_el"], "n_free_dofs": nfree,
        "total_direction_mass_kg": total_dir_mass, "cumulative_effective_mass_fraction": cum,
        "base_node_mass_note": "Mass lumped on the clamped base node does not participate in the modes.",
        "checks": checks, "response_node": resp_node, "response_z_m": float(z[resp_node]),
        "first_frequency_hz": modes[0]["frequency_hz"], "first_lateral_frequency_hz": first_lat["frequency_hz"],
        "stiffness_factor": stiff["stiffness_factor"], "damping_ratio": stiff["damping_ratio"],
        "note": "Reduced-order beam model (rail group + lumped masses); not a validated full 3D FEA model.",
        # internal arrays for dynamic response (not serialised to the API)
        "_omega": omega, "_phi": phi, "_gamma": {d: np.asarray(g) for d, g in gamma.items()},
    }


def public(modal: dict) -> dict:
    return {k: v for k, v in modal.items() if not k.startswith("_")}


def cantilever_benchmark(EI=1.0e4, mu=1.0, L=1.0, n_el=20) -> dict:
    """Uniform clamped-free beam: f_i = (beta_i L)^2 / (2 pi L^2) sqrt(EI / mu)."""
    le = L / n_el
    nd = 2 * (n_el + 1)
    K = np.zeros((nd, nd))
    M = np.zeros_like(K)
    for e in range(n_el):
        idx = slice(2 * e, 2 * e + 4)
        K[idx, idx] += _beam_k(EI, le)
        M[idx, idx] += _beam_m(mu, le)
    lam = eigh(K[2:, 2:], M[2:, 2:], eigvals_only=True)
    num = np.sqrt(lam[:3]) / (2 * np.pi)
    ana = np.array([b ** 2 / (2 * np.pi * L ** 2) * np.sqrt(EI / mu) for b in CANTILEVER_BETA_L])
    return {"numerical_hz": num.tolist(), "analytical_hz": ana.tolist(),
            "relative_error": (np.abs(num - ana) / ana).tolist(), "n_elements": n_el}


def model_benchmark(cfg: dict, mass: dict, stiff: dict) -> dict:
    """Same rail section without components: FE first bending mode vs. analytical uniform cantilever."""
    sp = stiff["section"]
    EI = stiff["E_effective_pa"] * sp["Iy"]
    mu = stiff["rail_mass_per_length_kg_m"]
    b = cantilever_benchmark(EI, mu, sp["L"], cfg["modal_model"]["n_elements"])
    b["description"] = "Bare rail group as uniform cantilever (no plates or components)"
    return b


def mac_matrix(phi_a: np.ndarray, phi_b: np.ndarray) -> np.ndarray:
    num = np.abs(phi_a.T @ phi_b) ** 2
    den = np.outer(np.sum(phi_a ** 2, axis=0), np.sum(phi_b ** 2, axis=0))
    return num / den


def compare_modes(pre: dict, post: dict, n: int | None = None) -> list[dict]:
    """Match post-test modes to pre-test modes by maximum MAC; report absolute and % frequency shift."""
    n = n or len(pre["modes"])
    pa, pb = pre["_phi"][:, :n], post["_phi"][:, : max(n + 2, n)]
    mac = mac_matrix(pa, pb)
    out = []
    for i in range(n):
        j = int(np.argmax(mac[i]))
        f0 = pre["modes"][i]["frequency_hz"]
        f1 = float(post["_omega"][j] / (2 * np.pi))
        out.append({"pre_mode": i + 1, "post_mode": j + 1, "mode_type": pre["modes"][i]["mode_type"],
                    "pre_hz": f0, "post_hz": f1, "shift_hz": f1 - f0, "shift_pct": 100 * (f1 - f0) / f0,
                    "mac": float(mac[i, j])})
    return out
