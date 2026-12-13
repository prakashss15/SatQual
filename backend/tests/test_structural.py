"""Member 3 tests: mass, CG, stiffness, stress, modal, vibration, FFT/PSD, qualification rules."""
import numpy as np
import pytest

from app.config import G0
from app.services.engineering import structural_bundle
from app.structural.free_vibration import simulate_free_vibration
from app.structural.modal_analysis import cantilever_benchmark, compare_modes
from app.structural.qualification import evaluate
from app.structural.random_vibration import profile_rms_g, synthesize
from app.structural.signal_processing import amplitude_spectrum, integrate_psd, rms, welch_psd
from app.structural.sine_sweep import run_sine_sweep


@pytest.fixture(scope="module")
def bundle(sat_cfg, profile):
    return structural_bundle(sat_cfg, profile)


def test_rail_mass_and_total(bundle, sat_cfg):
    a, h = sat_cfg["geometry"]["rail"]["side_m"], sat_cfg["geometry"]["height_m"]
    rail = next(p for p in bundle["mass"]["parts"] if p["kind"] == "rail")
    assert rail["mass_kg"] == pytest.approx(2700 * a * a * h)
    assert bundle["mass"]["total_mass_kg"] == pytest.approx(sum(p["mass_kg"] for p in bundle["mass"]["parts"]))
    assert bundle["geometry"]["warnings"] == []


def test_cg_point_masses():
    from app.structural.mass_properties import compute_mass_properties
    cfg = {"material": {"density_kg_m3": 1000.0}, "satellite": {"target_mass_kg": 3.0}}
    geo = {"envelope_m": [1, 1, 1], "parts": [
        {"id": "a", "name": "a", "kind": "component", "subsystem": "X", "structural": False, "mass_kg": 1.0,
         "center_m": [0, 0, 0], "size_m": [1e-3] * 3, "volume_m3": 1e-9},
        {"id": "b", "name": "b", "kind": "component", "subsystem": "X", "structural": False, "mass_kg": 2.0,
         "center_m": [3, 0, 0], "size_m": [1e-3] * 3, "volume_m3": 1e-9}]}
    # needs a rail and end plate for the calculation log: add tiny structural parts at origin
    geo["parts"] += [{"id": "r", "name": "r", "kind": "rail", "subsystem": "S", "structural": True, "mass_kg": None,
                      "center_m": [0, 0, 0], "size_m": [1e-6] * 3, "volume_m3": 1e-18},
                     {"id": "e", "name": "e", "kind": "end_plate", "subsystem": "S", "structural": True, "mass_kg": None,
                      "center_m": [0, 0, 0], "size_m": [1e-6] * 3, "volume_m3": 1e-18}]
    m = compute_mass_properties(cfg, geo)
    assert m["cg_m"][0] == pytest.approx(2.0, rel=1e-9)        # (1*0 + 2*3) / 3


def test_stiffness_and_stress(bundle, sat_cfg):
    k = bundle["stiffness"]
    sp = k["section"]
    assert k["k_tip_x_N_m"] == pytest.approx(3 * sp["E"] * sp["Iy"] / sp["L"] ** 3)
    assert k["k_axial_N_m"] == pytest.approx(sp["E"] * sp["A"] / sp["L"])
    s = bundle["stress"]
    assert s["axial_stress_pa"] == pytest.approx(s["axial_load_N"] / sp["A"])
    assert s["factor_of_safety"] == pytest.approx(sat_cfg["material"]["yield_strength_pa"] / s["combined_stress_pa"])


def test_sdof_frequency(bundle):
    s = bundle["stiffness"]["sdof"]["X"]
    assert s["fn_hz"] == pytest.approx(np.sqrt(s["k_N_m"] / s["m_kg"]) / (2 * np.pi))
    assert s["fd_hz"] < s["fn_hz"]


def test_modal_checks_and_boundary_conditions(bundle):
    md = bundle["modal"]
    ch = md["checks"]
    assert ch["unconstrained_rigid_body_modes"] == 6 and ch["K_constrained_positive_definite"]
    assert ch["K_symmetry_rel_error"] < 1e-12 and ch["M_positive_definite"]
    assert ch["max_residual"] < 1e-8 and ch["M_orthonormality_max_error"] < 1e-9
    assert all(m["frequency_hz"] > 0 for m in md["modes"])
    # Rayleigh SDOF (assumed shape) is an upper bound on the FE first bending frequency
    assert md["sdof_comparison"]["X"]["sdof_hz"] >= md["sdof_comparison"]["X"]["fe_hz"]


def test_cantilever_benchmark():
    b = cantilever_benchmark(n_el=20)
    assert max(b["relative_error"]) < 1e-4


def test_free_vibration_matches_analytical():
    fv = simulate_free_vibration(1.0, 4e6, 0.03, 1e-4, 0.0, 0.1, 20000)
    assert fv["summary"]["max_rel_error"] < 1e-6
    assert fv["summary"]["log_decrement_zeta"] == pytest.approx(0.03, rel=0.01)


def test_sine_sweep_resonance(bundle, profile):
    sw = run_sine_sweep(bundle["modal"], profile["sine_sweep"], time_domain=False)
    f1 = bundle["modal"]["first_lateral_frequency_hz"]
    assert sw["summary"]["frequency_at_peak_hz"] == pytest.approx(f1, rel=0.01)
    assert sw["transmissibility"][0] == pytest.approx(1.0, abs=0.02)     # rigid-body at low frequency


def test_fft_known_sine():
    fs, n = 1000.0, 1000
    t = np.arange(n) / fs
    f, a = amplitude_spectrum(2.5 * np.sin(2 * np.pi * 50 * t), fs)
    k = np.argmax(a)
    assert f[k] == pytest.approx(50.0) and a[k] == pytest.approx(2.5, rel=1e-3)
    assert rms(2.5 * np.sin(2 * np.pi * 50 * t)) == pytest.approx(2.5 / np.sqrt(2), rel=1e-6)


def test_psd_integral_equals_variance():
    x = np.random.default_rng(0).normal(0, 3.0, 2 ** 16)
    f, p = welch_psd(x, 1000.0, 1024)
    assert integrate_psd(f, p) == pytest.approx(np.var(x), rel=0.03)


def test_random_excitation_rms(profile):
    bp = profile["random_vibration"]["psd_breakpoints_hz_g2"]
    s = synthesize(bp, 10000, 4.0, 3)
    assert rms(s["a_m_s2"]) / G0 == pytest.approx(profile_rms_g(bp), rel=0.002)


def test_frequency_shift_known_stiffness_reduction(sat_cfg, profile, bundle):
    post = structural_bundle(sat_cfg, profile, stiffness_factor=0.81)
    c = compare_modes(bundle["modal"], post["modal"], 3)
    for m in c:
        assert m["shift_pct"] == pytest.approx(-10.0, abs=1e-6)   # sqrt(0.81) - 1 = -10 %
        assert m["mac"] == pytest.approx(1.0)


def test_qualification_rules():
    crit = [{"id": "A", "description": "a", "metric": "a", "operator": ">=", "limit": 1, "unit": "-"},
            {"id": "B", "description": "b", "metric": "b", "operator": "in", "limit": ["NORMAL"], "unit": "state"}]
    assert evaluate({"a": 2, "b": "NORMAL"}, crit)["overall"] == "PASS"
    assert evaluate({"a": 0, "b": "NORMAL"}, crit)["overall"] == "FAIL"
    assert evaluate({"a": 2, "b": None}, crit)["overall"] == "INCONCLUSIVE"
    assert evaluate({"a": 0, "b": None}, crit)["overall"] == "FAIL"
    assert evaluate({"a": 2, "b": "UNKNOWN"}, crit)["overall"] == "INCONCLUSIVE"
