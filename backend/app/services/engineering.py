"""Engineering facade shared by the campaign engine, API endpoints and scripts (no Flask dependency)."""
from __future__ import annotations

import numpy as np

from app.config import G0
from app.structural.free_vibration import simulate_free_vibration
from app.structural.geometry import build_geometry
from app.structural.mass_properties import compute_mass_properties
from app.structural.modal_analysis import model_benchmark, public, solve_modes
from app.structural.random_vibration import run_random_vibration
from app.structural.signal_processing import amplitude_spectrum, classify_peaks, spectral_peaks
from app.structural.sine_sweep import run_sine_sweep
from app.structural.stiffness import compute_stiffness
from app.structural.stress_analysis import compute_stress


def fos_required(profile: dict) -> float:
    for c in profile.get("criteria", []):
        if c["metric"] == "min_factor_of_safety":
            return float(c["limit"])
    return 1.25


def response_z(sat_cfg: dict, profile: dict) -> float:
    loc = profile.get("response_location")
    for c in sat_cfg["components"]:
        if c["id"] == loc:
            return float(c["center_m"][2])
    return float(sat_cfg["geometry"]["height_m"])


def structural_bundle(sat_cfg: dict, profile: dict, stiffness_factor: float = 1.0,
                      damping_ratio: float | None = None) -> dict:
    if not 0.05 <= stiffness_factor <= 1.5:
        raise ValueError("stiffness_factor must be within 0.05 .. 1.5")
    if damping_ratio is not None and not 0 < damping_ratio < 0.5:
        raise ValueError("damping_ratio must be within (0, 0.5)")
    geo = build_geometry(sat_cfg)
    mass = compute_mass_properties(sat_cfg, geo)
    stiff = compute_stiffness(sat_cfg, mass, stiffness_factor, damping_ratio)
    stress = compute_stress(sat_cfg, mass, stiff, fos_required(profile))
    modal = solve_modes(sat_cfg, mass, stiff, response_z=response_z(sat_cfg, profile))
    modal["benchmark"] = model_benchmark(sat_cfg, mass, stiff)
    modal["sdof_comparison"] = {
        ax: {"sdof_hz": stiff["sdof"][ax]["fn_hz"],
             "fe_hz": next((m["frequency_hz"] for m in modal["modes"]
                            if m["mode_type"] == ({"X": "Bending X", "Y": "Bending Y", "Z": "Axial Z"}[ax])), None)}
        for ax in ("X", "Y", "Z")}
    for v in modal["sdof_comparison"].values():
        v["difference_pct"] = None if v["fe_hz"] is None else 100 * (v["sdof_hz"] - v["fe_hz"]) / v["fe_hz"]
    return {"geometry": geo, "mass": mass, "stiffness": stiff, "stress": stress, "modal": modal}


def free_vibration(bundle: dict, profile: dict, axis: str = "X", overrides: dict | None = None) -> dict:
    fv = {**profile.get("free_vibration", {}), **(overrides or {})}
    s = bundle["stiffness"]["sdof"][axis]
    return simulate_free_vibration(s["m_kg"], s["k_N_m"], s["zeta"], float(fv.get("initial_displacement_m", 1e-4)),
                                   float(fv.get("initial_velocity_m_s", 0.0)), float(fv.get("duration_s", 0.25)),
                                   float(fv.get("fs_hz", 10000)))


def sine_sweep(bundle: dict, profile: dict, overrides: dict | None = None, time_domain=True) -> dict:
    cfg = {**profile["sine_sweep"], **(overrides or {})}
    return run_sine_sweep(bundle["modal"], cfg, time_domain=time_domain)


def random_vibration(bundle: dict, profile: dict, overrides: dict | None = None) -> dict:
    cfg = {**profile["random_vibration"], **(overrides or {})}
    return run_random_vibration(bundle["modal"], cfg)


def fft_analysis(random_res: dict, modal: dict, sweep: dict | None = None) -> dict:
    """FFT of the random-vibration absolute response; peaks classified against modal frequencies."""
    fs = random_res["summary"]["fs_hz"]
    f, amp = amplitude_spectrum(random_res["absolute_acceleration_m_s2"], fs)
    f_in, amp_in = amplitude_spectrum(random_res["base_m_s2"], fs)
    # Transmissibility-like ratio of smoothed spectra highlights structural amplification
    k = 41
    ker = np.ones(k) / k
    ratio = np.convolve(amp, ker, "same") / np.maximum(np.convolve(amp_in, ker, "same"), 1e-12)
    band = (f >= random_res["summary"]["breakpoints_hz_g2"][0][0]) & (f <= random_res["summary"]["breakpoints_hz_g2"][-1][0])
    peaks = spectral_peaks(f[band], ratio[band], n_max=6, rel_prominence=0.1)
    modal_hz = [m["frequency_hz"] for m in modal["modes"]]
    cls = classify_peaks(peaks, modal_hz, [], tol=0.05)
    dom = float(f[band][np.argmax(np.convolve(amp, ker, "same")[band])])
    return {"f_hz": f, "response_amp_m_s2": amp, "input_amp_m_s2": amp_in, "smoothed_ratio": ratio,
            "summary": {"fs_hz": fs, "n": len(random_res["t"]), "resolution_hz": fs / len(random_res["t"]),
                        "window": "hann (coherent-gain corrected)", "dominant_response_hz": dom,
                        "peaks": cls, "smoothing_bins": k,
                        "note": "Peaks of the smoothed output/input spectral ratio are compared with modal "
                                "frequencies (+/-5 %); unmatched peaks are not called natural frequencies."}}


def to_g(x):
    return np.asarray(x) / G0


__all__ = ["structural_bundle", "free_vibration", "sine_sweep", "random_vibration", "fft_analysis", "public"]
