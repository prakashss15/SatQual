"""Numerical validation benchmarks + database performance measurement (independent of the web interface).

Run:  .venv\\Scripts\\python scripts\\validate_project.py
Writes results/validation/validation_report.{json,md} and results/validation/db_performance.json
"""
import json
import platform
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import G0, load_qualification_profile, load_satellite_config  # noqa: E402
from app.services.engineering import structural_bundle  # noqa: E402
from app.structural.free_vibration import simulate_free_vibration  # noqa: E402
from app.structural.mass_properties import compute_mass_properties  # noqa: E402
from app.structural.modal_analysis import cantilever_benchmark, compare_modes  # noqa: E402
from app.structural.random_vibration import profile_rms_g, synthesize  # noqa: E402
from app.structural.signal_processing import amplitude_spectrum, dominant_frequency, integrate_psd, rms, welch_psd  # noqa: E402

OUT = ROOT / "results" / "validation"
rows = []


def check(name, description, expected, computed, tol, unit=""):
    abs_err = abs(computed - expected)
    rel_err = abs_err / abs(expected) if expected != 0 else abs_err
    rows.append({"benchmark": name, "description": description, "expected": expected, "computed": computed,
                 "abs_error": abs_err, "rel_error": rel_err, "tolerance_rel": tol, "unit": unit,
                 "result": "PASS" if rel_err <= tol else "FAIL"})


def main():
    sat, prof = load_satellite_config(), load_qualification_profile()

    # 1 rectangular component mass: 0.1 x 0.05 x 0.02 m aluminium
    check("B01 box mass", "m = rho*V for a 100x50x20 mm Al block", 2700 * 0.1 * 0.05 * 0.02,
          2700 * float(np.prod([0.1, 0.05, 0.02])), 1e-12, "kg")

    # 2 CG of known point masses: 1 kg at x=0, 2 kg at x=3 -> 2 m
    geo = {"envelope_m": [1, 1, 1], "parts": [
        {"id": i, "name": i, "kind": k, "subsystem": "S", "structural": s, "mass_kg": m, "center_m": c,
         "size_m": [1e-6] * 3, "volume_m3": 1e-18}
        for i, k, s, m, c in [("r", "rail", True, None, [0, 0, 0]), ("e", "end_plate", True, None, [0, 0, 0]),
                              ("a", "component", False, 1.0, [0, 0, 0]), ("b", "component", False, 2.0, [3, 0, 0])]]}
    cg = compute_mass_properties({"material": {"density_kg_m3": 1.0}, "satellite": {"target_mass_kg": 3}}, geo)["cg_m"][0]
    check("B02 centre of gravity", "CG of 1 kg @ x=0 and 2 kg @ x=3 m", 2.0, cg, 1e-9, "m")

    # 3 analytical beam stiffness
    b = structural_bundle(sat, prof)
    sp = b["stiffness"]["section"]
    check("B03 cantilever stiffness", "k = 3EI/L^3 for the rail-group section", 3 * sp["E"] * sp["Iy"] / sp["L"] ** 3,
          b["stiffness"]["k_tip_x_N_m"], 1e-12, "N/m")

    # 4 SDOF natural frequency
    m_, k_ = 2.0, 8.0e5
    fv = simulate_free_vibration(m_, k_, 0.02, 1e-3, 0.0, 1.0, 20000)
    check("B04 SDOF natural frequency", "fn = sqrt(k/m)/2pi for m=2 kg, k=8e5 N/m", np.sqrt(k_ / m_) / (2 * np.pi),
          fv["summary"]["fn_hz"], 1e-12, "Hz")
    check("B04b SDOF FFT peak", "Dominant FFT frequency of numerical free response vs fd", fv["summary"]["fd_hz"],
          fv["summary"]["fft_dominant_hz"], 0.01, "Hz")

    # 5 damped free vibration
    check("B05 damped free vibration", "max|x_num - x_analytical| relative to x0 (expected 0)", 1.0,
          1.0 + fv["summary"]["max_rel_error"], 1e-6, "-")
    check("B05b log decrement", "zeta identified from numerical decay vs input 0.02", 0.02,
          fv["summary"]["log_decrement_zeta"], 0.01, "-")

    # 6 uniform cantilever modes
    cb = cantilever_benchmark(1.0e4, 1.0, 1.0, 20)
    for i in range(3):
        check(f"B06 cantilever mode {i+1}", "20-element beam vs (beta_i L)^2/(2pi L^2) sqrt(EI/mu)",
              cb["analytical_hz"][i], cb["numerical_hz"][i], 1e-4, "Hz")

    # 7 known sinusoid FFT peak  8 known sinusoid RMS
    fs, n = 2048.0, 4096
    t = np.arange(n) / fs
    x = 3.0 * np.sin(2 * np.pi * 125.0 * t)
    f, a = amplitude_spectrum(x, fs)
    check("B07 FFT peak frequency", "125 Hz sine on an exact bin", 125.0, dominant_frequency(f, a), 1e-9, "Hz")
    check("B07b FFT amplitude", "Hann coherent-gain corrected amplitude of 3.0 sine", 3.0, float(a.max()), 1e-3, "-")
    check("B08 sine RMS", "RMS of A sin = A/sqrt(2)", 3.0 / np.sqrt(2), rms(x), 1e-6, "-")

    # 9 PSD integration vs variance
    y = np.random.default_rng(1).normal(0, 2.0, 2 ** 17)
    fw, pw = welch_psd(y, 1000.0, 2048)
    check("B09 PSD integral", "integral of Welch PSD vs sample variance (white noise)", float(np.var(y)),
          integrate_psd(fw, pw), 0.02, "unit^2")

    # 10 random excitation RMS vs target PSD
    bp = prof["random_vibration"]["psd_breakpoints_hz_g2"]
    s = synthesize(bp, 10000, 4.0, 7)
    check("B10 random RMS", "generated time-history RMS vs exact profile RMS", profile_rms_g(bp),
          rms(s["a_m_s2"]) / G0, 0.005, "g")
    rv = __import__("app.services.engineering", fromlist=["x"]).random_vibration(b, prof)["summary"]
    check("B10b response RMS", "time-domain modal response RMS vs analytical integral |T|^2 S_in",
          rv["response_rms_analytical_g"], rv["response_rms_g"], 0.03, "g")

    # 11 frequency shift for known stiffness reduction (k x 0.81 -> -10 %)
    post = structural_bundle(sat, prof, stiffness_factor=0.81)
    shift = compare_modes(b["modal"], post["modal"], 1)[0]["shift_pct"]
    check("B11 frequency shift", "k x 0.81 -> f x 0.9 => -10 %", -10.0, shift, 1e-9, "%")

    # Reduced-order model vs Rayleigh SDOF (informative: Rayleigh is an upper bound)
    sc = b["modal"]["sdof_comparison"]["X"]
    info = {"rayleigh_sdof_hz": sc["sdof_hz"], "fe_first_bending_hz": sc["fe_hz"], "difference_pct": sc["difference_pct"]}

    OUT.mkdir(parents=True, exist_ok=True)
    report = {"environment": env(), "benchmarks": rows, "summary": {
        "total": len(rows), "passed": sum(r["result"] == "PASS" for r in rows)}, "informative": info}
    (OUT / "validation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    md = ["# SatQual numerical validation report", "", f"Environment: {report['environment']}", "",
          "| Benchmark | Description | Expected | Computed | Abs. error | Rel. error | Tolerance | Result |",
          "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['benchmark']} | {r['description']} | {r['expected']:.6g} {r['unit']} | {r['computed']:.6g} | "
                  f"{r['abs_error']:.3e} | {r['rel_error']:.3e} | {r['tolerance_rel']:.0e} | {r['result']} |")
    md += ["", f"**{report['summary']['passed']} / {report['summary']['total']} benchmarks passed.**", "",
           f"Informative: Rayleigh SDOF {info['rayleigh_sdof_hz']:.1f} Hz vs reduced-order FE {info['fe_first_bending_hz']:.1f} Hz "
           f"({info['difference_pct']:+.1f} %; the assumed-shape Rayleigh estimate is an upper bound)."]
    (OUT / "validation_report.md").write_text("\n".join(md), encoding="utf-8")
    for r in rows:
        print(f"{r['result']:4}  {r['benchmark']:28} rel.err {r['rel_error']:.2e}  (tol {r['tolerance_rel']:.0e})")
    print(f"\n{report['summary']['passed']}/{report['summary']['total']} passed -> {OUT / 'validation_report.md'}")
    db_benchmark()
    return 0 if report["summary"]["passed"] == report["summary"]["total"] else 1


def env():
    import scipy
    import sklearn
    return {"python": platform.python_version(), "os": platform.platform(), "machine": platform.machine(),
            "processor": platform.processor(), "numpy": np.__version__, "scipy": scipy.__version__,
            "scikit_learn": sklearn.__version__}


def db_benchmark():
    """Measure real insert / query times on a temporary SQLite database (production DB untouched)."""
    from app import create_app
    from app.config import TestSettings, load_sensor_limits, sensor_limits_for
    from app.database import archive_service as arch
    from app.database import repositories as repo
    from app.extensions import db
    from app.services.campaign_service import create_campaign
    from app.telemetry.fault_injection import generate_telemetry
    from app.telemetry.sensor_simulator import SimParams

    tmp = Path(tempfile.mkdtemp(dir=ROOT / "results" / "validation"))
    app = create_app(TestSettings(tmp))
    lim = load_sensor_limits()
    res = {"environment": env(), "measurements": []}
    with app.app_context():
        for n in (1000, 10000):
            raw, _, _ = generate_telemetry(SimParams(n_samples=n, seed=n), sensor_limits_for(lim, "ground"), [])
            c = create_campaign(f"bench {n}", "healthy", n)
            t0 = time.perf_counter()
            arch.store_raw_batch(c, "baseline", raw, "synthetic", "ground", n, 1.0)
            db.session.commit()
            ins = time.perf_counter() - t0
            rec = n * 11
            t0 = time.perf_counter()
            page = repo.browse("raw_telemetry", {"campaign_id": c.id, "sensor_id": "battery_temp", "page": 5, "page_size": 100})
            q1 = time.perf_counter() - t0
            t0 = time.perf_counter()
            from app.services.telemetry_service import load_raw_wide
            load_raw_wide(c.id, "baseline")
            q2 = time.perf_counter() - t0
            res["measurements"].append({"records": rec, "insert_s": ins, "insert_records_per_s": rec / ins,
                                        "filtered_page_query_ms": q1 * 1000, "full_phase_load_s": q2,
                                        "page_total": page["total"]})
            print(f"DB: {rec:>7} records inserted in {ins:.2f} s ({rec/ins:,.0f} rec/s); filtered page "
                  f"{q1*1000:.1f} ms; full phase load {q2:.2f} s")
        db.session.remove()
        db.engine.dispose()
    (OUT / "db_performance.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
