"""Broadband random base excitation from a piecewise one-sided acceleration PSD.

Units: profile in g^2/Hz; internally (m/s^2)^2/Hz = g^2/Hz * g0^2.  RMS = sqrt( integral PSD df ).
This is a POWER spectral density (variance per Hz), not an amplitude spectral density.

Synthesis (random-phase multisine, seeded):  N samples, df = fs/N,
    A_k = sqrt(2 G(f_k) df),  X_k = (N/2) A_k exp(i phi_k),  x = irfft(X)
so that var(x) = sum G(f_k) df  (exact discrete RMS) and the signal is exactly periodic with period N/fs.
Response: modal recursive filters driven by two periods; the first period is discarded so the retained period is the
periodic steady state (no circular-convolution artefact, no start-up transient). Analytical response PSD
S_out = |T(f)|^2 S_in is computed independently and compared with the Welch estimate.
Profile levels are EDUCATIONAL assumptions unless a verified external profile is supplied.
"""
from __future__ import annotations

import numpy as np

from app.config import G0
from app.structural.dynamic_response import ModalResponse
from app.structural.signal_processing import integrate_psd, rms, welch_psd


def psd_profile(f: np.ndarray, breakpoints: list[list[float]], method: str = "loglog") -> np.ndarray:
    """Target PSD in g^2/Hz at frequencies f (zero outside the breakpoint band)."""
    bp = np.asarray(breakpoints, dtype=float)
    fb, pb = bp[:, 0], bp[:, 1]
    f = np.asarray(f, dtype=float)
    out = np.zeros_like(f)
    m = (f >= fb[0]) & (f <= fb[-1])
    if method == "loglog":
        out[m] = np.exp(np.interp(np.log(f[m]), np.log(fb), np.log(pb)))
    elif method == "linear":
        out[m] = np.interp(f[m], fb, pb)
    else:
        raise ValueError("interpolation must be 'loglog' or 'linear'")
    return out


def profile_rms_g(breakpoints: list[list[float]], method: str = "loglog") -> float:
    """Exact RMS of the continuous profile (piecewise power-law or linear integration)."""
    total = 0.0
    for (f1, p1), (f2, p2) in zip(breakpoints, breakpoints[1:]):
        if method == "linear":
            total += 0.5 * (p1 + p2) * (f2 - f1)
            continue
        n = np.log(p2 / p1) / np.log(f2 / f1)
        if abs(n + 1) < 1e-12:
            total += p1 * f1 * np.log(f2 / f1)
        else:
            total += p1 * f1 / (n + 1) * ((f2 / f1) ** (n + 1) - 1)
    return float(np.sqrt(total))


def slopes_db_oct(breakpoints):
    return [float(10 * np.log10(p2 / p1) / np.log2(f2 / f1)) for (f1, p1), (f2, p2) in zip(breakpoints, breakpoints[1:])]


def synthesize(breakpoints, fs: float, duration: float, seed: int, method="loglog") -> dict:
    n = int(round(fs * duration))
    if not 1024 <= n <= 1_000_000:
        raise ValueError("fs x duration must give 1,024 .. 1,000,000 samples")
    if breakpoints[-1][0] >= fs / 2:
        raise ValueError("PSD upper frequency must be below Nyquist")
    f = np.fft.rfftfreq(n, 1.0 / fs)
    df = fs / n
    G_si = psd_profile(f, breakpoints, method) * G0 ** 2
    amp = np.sqrt(2.0 * G_si * df)
    rng = np.random.default_rng(seed)
    phase = rng.uniform(0, 2 * np.pi, len(f))
    X = (n / 2.0) * amp * np.exp(1j * phase)
    X[0] = 0.0
    if n % 2 == 0:
        X[-1] = 0.0
    x = np.fft.irfft(X, n=n)
    return {"t": np.arange(n) / fs, "a_m_s2": x, "bins_hz": f, "target_si": G_si, "df": df, "n": n}


def run_random_vibration(modal: dict, cfg: dict, nperseg: int = 4096) -> dict:
    axis = cfg.get("axis", "X")
    fs = float(cfg["fs_hz"])
    dur = float(cfg["duration_s"])
    bp = [list(map(float, p)) for p in cfg["psd_breakpoints_hz_g2"]]
    method = cfg.get("interpolation", "loglog")
    seed = int(cfg.get("seed", 0))
    exc = synthesize(bp, fs, dur, seed, method)
    a = exc["a_m_s2"]
    resp = ModalResponse(modal, axis, cfg.get("damping_ratio"))
    r = resp.time_response(a, fs, periodic=True)
    a_abs = r["absolute_acceleration_m_s2"]
    x_rel = r["relative_displacement_m"]

    fw, s_in = welch_psd(a, fs, nperseg)
    _, s_out = welch_psd(a_abs, fs, nperseg)
    _, s_disp = welch_psd(x_rel, fs, nperseg)
    tgt = psd_profile(fw, bp, method) * G0 ** 2
    fr = resp.frf(np.maximum(fw, 1e-6))
    s_out_ana = np.abs(fr["T_abs"]) ** 2 * tgt
    s_disp_ana = np.abs(fr["H_rel"]) ** 2 * tgt

    band = (fw >= bp[0][0]) & (fw <= bp[-1][0])
    ratio_db = 10 * np.log10(s_in[band] / tgt[band])
    # Analytical response RMS on a fine grid (independent of Welch)
    ff = np.geomspace(bp[0][0], bp[-1][0], 20000)
    frf_f = resp.frf(ff)
    tg_f = psd_profile(ff, bp, method) * G0 ** 2
    resp_rms_ana = np.sqrt(np.trapezoid(np.abs(frf_f["T_abs"]) ** 2 * tg_f, ff))
    disp_rms_ana = np.sqrt(np.trapezoid(np.abs(frf_f["H_rel"]) ** 2 * tg_f, ff))

    target_rms = profile_rms_g(bp, method)
    in_rms = rms(a) / G0
    out_rms = rms(a_abs) / G0
    first = next((m for m in modal["modes"] if m["mode_type"] == f"Bending {axis}"), modal["modes"][0]) \
        if axis in "XY" else next((m for m in modal["modes"] if m["mode_type"] == "Axial Z"), modal["modes"][0])
    fn = first["frequency_hz"]
    Q = 1 / (2 * resp.zeta)
    miles = float(np.sqrt(np.pi / 2 * fn * Q * psd_profile(np.array([fn]), bp, method)[0])) if bp[0][0] <= fn <= bp[-1][0] else None
    return {
        "axis": axis, "t": exc["t"], "base_m_s2": a, **r,
        "psd": {"f_hz": fw, "input_si": s_in, "response_si": s_out, "rel_disp_m2_hz": s_disp, "target_si": tgt,
                "response_analytical_si": s_out_ana, "rel_disp_analytical_m2_hz": s_disp_ana},
        "summary": {
            "axis": axis, "fs_hz": fs, "duration_s": dur, "samples": exc["n"], "seed": seed,
            "interpolation": method, "breakpoints_hz_g2": bp, "slopes_db_per_octave": slopes_db_oct(bp),
            "frequency_resolution_hz": exc["df"], "welch_nperseg": int(min(nperseg, exc["n"])),
            "welch_resolution_hz": fs / min(nperseg, exc["n"]),
            "target_rms_g": target_rms,
            "discrete_target_rms_g": float(np.sqrt(np.sum(exc["target_si"]) * exc["df"]) / G0),
            "input_rms_g": in_rms, "input_rms_welch_g": float(np.sqrt(integrate_psd(fw, s_in)) / G0),
            "input_rms_error_pct": 100 * (in_rms - target_rms) / target_rms,
            "welch_vs_target_mean_db": float(np.mean(ratio_db)), "welch_vs_target_max_abs_db": float(np.max(np.abs(ratio_db))),
            "response_rms_g": out_rms, "response_rms_analytical_g": float(resp_rms_ana / G0),
            "response_rms_welch_g": float(np.sqrt(integrate_psd(fw, s_out)) / G0),
            "response_3sigma_g": 3 * out_rms,
            "peak_input_accel_g": float(np.max(np.abs(a)) / G0),
            "peak_abs_accel_g": float(np.max(np.abs(a_abs)) / G0),
            "rel_disp_rms_m": rms(x_rel), "rel_disp_rms_analytical_m": float(disp_rms_ana),
            "max_rel_disp_m": float(np.max(np.abs(x_rel))), "amplification_rms": out_rms / in_rms,
            "miles_first_mode_g": miles, "miles_mode_hz": fn,
            "response_node": resp.node, "damping_ratio": resp.zeta,
            "method": "Random-phase multisine; modal recursive filters (periodic steady state); Welch Hann 50% overlap",
            "note": "Miles' equation is an SDOF estimate shown for comparison only.",
        },
    }
