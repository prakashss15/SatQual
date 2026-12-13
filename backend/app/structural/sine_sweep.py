"""Sinusoidal base-excitation sweep.

Steady-state frequency response (the primary result, valid for slow sweeps):
    |a_abs| = A_b |T_abs(f)|,   |x_rel| = A_b |H_rel(f)|,   A_b = amplitude_g * g0
Optional time-domain illustration: a FAST logarithmic chirp (default 4 s for 20-2000 Hz) simulated with the modal
recursive filters. Because the sweep is far faster than a real test (e.g. octaves per minute), resonant amplitudes
do not fully build up; the time-domain peaks are therefore lower than the steady-state values and are reported
separately, never as the qualification result.
Excitation levels are ILLUSTRATIVE assumptions, not launch-provider requirements.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from app.config import G0
from app.structural.dynamic_response import ModalResponse
from app.structural.signal_processing import half_power_damping, spectral_peaks


def sweep_frequencies(f0, f1, n, kind="log"):
    if kind == "log":
        return np.geomspace(f0, f1, n)
    if kind == "linear":
        return np.linspace(f0, f1, n)
    raise ValueError("sweep_type must be 'log' or 'linear'")


def run_sine_sweep(modal: dict, cfg: dict, time_domain: bool = True) -> dict:
    axis = cfg.get("axis", "X")
    f0, f1 = float(cfg["f_start_hz"]), float(cfg["f_end_hz"])
    amp = float(cfg["amplitude_g"]) * G0
    kind = cfg.get("sweep_type", "log")
    n = int(cfg.get("n_frequency_points", 2000))
    if not (0 < f0 < f1) or not (10 <= n <= 20000):
        raise ValueError("Invalid sweep range or number of frequency points")
    zeta = cfg.get("damping_ratio")
    resp = ModalResponse(modal, axis, zeta)
    f = sweep_frequencies(f0, f1, n, kind)
    fr = resp.frf(f)
    T, H = np.abs(fr["T_abs"]), np.abs(fr["H_rel"])
    a_abs = amp * T
    x_rel = amp * H
    peaks = spectral_peaks(f, T, n_max=6, rel_prominence=0.02)
    for p in peaks:
        p["transmissibility"] = p.pop("value")
        p["damping_estimate"] = half_power_damping(f, T, p["frequency_hz"])
        p["abs_accel_g"] = p["transmissibility"] * amp / G0
    out = {
        "axis": axis, "frequencies_hz": f, "transmissibility": T, "phase_deg": np.degrees(np.angle(fr["T_abs"])),
        "abs_accel_m_s2": a_abs, "rel_disp_m": x_rel,
        "summary": {
            "axis": axis, "f_start_hz": f0, "f_end_hz": f1, "amplitude_g": amp / G0, "sweep_type": kind,
            "damping_ratio": resp.zeta, "response_node": resp.node,
            "resonances": peaks, "first_resonance_hz": peaks[0]["frequency_hz"] if peaks else None,
            "max_transmissibility": float(np.max(T)), "peak_abs_accel_g": float(np.max(a_abs) / G0),
            "peak_abs_accel_m_s2": float(np.max(a_abs)), "max_rel_disp_m": float(np.max(x_rel)),
            "frequency_at_peak_hz": float(f[np.argmax(T)]),
            "method": "Steady-state modal frequency response",
        },
    }
    if time_domain:
        fs = float(cfg.get("fs_hz", 10000))
        dur = float(cfg.get("time_domain_duration_s", 4.0))
        if f1 >= fs / 2:
            raise ValueError("f_end must be below Nyquist for the time-domain sweep")
        ns = int(round(fs * dur))
        if not 100 <= ns <= 400_000:
            raise ValueError("time-domain sweep must contain 100 .. 400,000 samples")
        t = np.arange(ns) / fs
        method = "logarithmic" if kind == "log" else "linear"
        a_b = amp * signal.chirp(t, f0=f0, t1=t[-1], f1=f1, method=method, phi=-90)
        r = resp.time_response(a_b, fs)
        inst = f0 * (f1 / f0) ** (t / t[-1]) if kind == "log" else f0 + (f1 - f0) * t / t[-1]
        out["time"] = {"t": t, "base_m_s2": a_b, "inst_freq_hz": inst, **r}
        out["summary"]["time_domain"] = {
            "fs_hz": fs, "duration_s": dur, "samples": ns,
            "peak_abs_accel_g": float(np.max(np.abs(r["absolute_acceleration_m_s2"])) / G0),
            "max_rel_disp_m": float(np.max(np.abs(r["relative_displacement_m"]))),
            "note": "Fast illustrative sweep: resonant build-up is incomplete; steady-state values govern.",
        }
    return out
