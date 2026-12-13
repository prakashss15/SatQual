"""Free vibration of the Level-1 SDOF model: m x'' + c x' + k x = 0, numerical vs. analytical.

Analytical underdamped solution (zeta < 1):
    x(t) = e^{-zeta wn t} [ x0 cos(wd t) + (v0 + zeta wn x0)/wd sin(wd t) ]
Envelope: +/- X e^{-zeta wn t},  X = sqrt(x0^2 + ((v0 + zeta wn x0)/wd)^2)
Numerical: scipy.integrate.solve_ivp (DOP853, rtol 1e-10, atol 1e-14).
Damping identification: logarithmic decrement delta = ln(x_i / x_{i+1}), zeta = delta / sqrt(4 pi^2 + delta^2).
"""
from __future__ import annotations

import numpy as np
from scipy.integrate import solve_ivp
from scipy.signal import find_peaks

from app.structural.signal_processing import amplitude_spectrum, dominant_frequency


def analytical(t, m, k, zeta, x0, v0):
    wn = np.sqrt(k / m)
    wd = wn * np.sqrt(1 - zeta ** 2)
    e = np.exp(-zeta * wn * t)
    B = (v0 + zeta * wn * x0) / wd
    x = e * (x0 * np.cos(wd * t) + B * np.sin(wd * t))
    v = e * ((-zeta * wn) * (x0 * np.cos(wd * t) + B * np.sin(wd * t)) + wd * (-x0 * np.sin(wd * t) + B * np.cos(wd * t)))
    a = -(2 * zeta * wn * v + wn * wn * x)
    env = np.sqrt(x0 ** 2 + B ** 2) * e
    return x, v, a, env


def simulate_free_vibration(m: float, k: float, zeta: float, x0: float = 1e-4, v0: float = 0.0,
                            duration: float = 0.25, fs: float = 10000.0) -> dict:
    if not (m > 0 and k > 0 and 0 <= zeta < 1):
        raise ValueError("Requires m > 0, k > 0 and 0 <= zeta < 1 (underdamped)")
    n = int(round(duration * fs))
    if not 16 <= n <= 2_000_000:
        raise ValueError("duration x fs must give 16 .. 2,000,000 samples")
    t = np.arange(n) / fs
    wn = np.sqrt(k / m)
    c = 2 * zeta * np.sqrt(k * m)
    sol = solve_ivp(lambda _t, y: [y[1], -(c * y[1] + k * y[0]) / m], (0, t[-1]), [x0, v0], t_eval=t,
                    method="DOP853", rtol=1e-10, atol=1e-14)
    if not sol.success:
        raise RuntimeError(f"Free-vibration integration failed: {sol.message}")
    xn, vn = sol.y
    an = -(c * vn + k * xn) / m
    xa, va, aa, env = analytical(t, m, k, zeta, x0, v0)
    scale = max(np.max(np.abs(xa)), 1e-30)
    max_err = float(np.max(np.abs(xn - xa)))

    pk, _ = find_peaks(xn)
    zeta_est = None
    if len(pk) >= 3:
        ratios = np.log(xn[pk[:-1]] / xn[pk[1:]])
        ratios = ratios[np.isfinite(ratios) & (ratios > 0)]
        if len(ratios):
            delta = float(np.mean(ratios))
            zeta_est = delta / np.sqrt(4 * np.pi ** 2 + delta ** 2)
    f, amp = amplitude_spectrum(xn, fs, detrend=False)
    fd = wn * np.sqrt(1 - zeta ** 2) / (2 * np.pi)
    return {
        "t": t, "x_num": xn, "v_num": vn, "a_num": an, "x_ana": xa, "v_ana": va, "a_ana": aa, "envelope": env,
        "summary": {
            "m_kg": m, "k_N_m": k, "zeta": zeta, "c_Ns_m": c, "fn_hz": wn / (2 * np.pi), "fd_hz": fd,
            "x0_m": x0, "v0_m_s": v0, "fs_hz": fs, "duration_s": duration, "samples": n,
            "max_abs_error_m": max_err, "max_rel_error": max_err / scale,
            "log_decrement_zeta": zeta_est, "fft_dominant_hz": dominant_frequency(f, amp, 1.0),
            "fft_resolution_hz": fs / n,
            "method": "solve_ivp DOP853 vs closed-form underdamped solution",
        },
    }
