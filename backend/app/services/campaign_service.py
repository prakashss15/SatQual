"""Integrated qualification campaign engine (27 persistent stages).

Each stage runs in its own short transaction and is logged in campaign_stages. Any exception marks the failing stage
and the campaign FAILED with the error message; a failed campaign is never reported as COMPLETED.
Outcomes (PASS / FAIL / INCONCLUSIVE) are computed from the simulation, never forced.
"""
from __future__ import annotations

import time
import traceback

import numpy as np
import pandas as pd
from flask import current_app

from app.config import (G0, deep_merge, load_qualification_profile, load_satellite_config, load_sensor_limits,
                        sensor_limits_for, validate_profile, validate_satellite, validate_sensor_limits)
from app.database import archive_service as arch
from app.database.export_service import metadata, write_csv, write_json
from app.database.initialization import seed_reference_data
from app.database.models import Campaign, CampaignStage, Satellite
from app.extensions import db
from app.reports import graph_generator as gg
from app.services import engineering as eng
from app.structural.modal_analysis import compare_modes, public
from app.structural.qualification import evaluate
from app.telemetry import SENSORS
from app.telemetry.fault_injection import generate_telemetry
from app.telemetry.pipeline import analyse, processed_long, processed_wide
from app.telemetry.sensor_simulator import EPOCH, SimParams
from app.utils.serialization import jsonable, utcnow

STAGES = [
    "Create or select satellite", "Save satellite configuration snapshot", "Save sensor-limit configuration",
    "Save qualification-profile configuration", "Generate baseline health telemetry",
    "Archive raw baseline telemetry", "Preprocess baseline telemetry", "Detect baseline anomalies",
    "Evaluate initial functional health", "Calculate mass properties", "Calculate stiffness and stress",
    "Initial modal analysis", "Baseline sine-sweep analysis", "Random-vibration analysis",
    "FFT and PSD processing", "Store vibration measurements and results", "Apply configured degradation",
    "Post-test modal analysis", "Post-test sine-sweep analysis", "Generate post-test health telemetry",
    "Preprocess post-test telemetry", "Detect post-test anomalies", "Compare pre-test and post-test results",
    "Evaluate qualification criteria", "Save campaign results", "Generate processed datasets",
    "Generate PDF engineering report",
]

DEFAULT_OPTIONS = {
    "telemetry": {"n_samples": 5000, "dt_s": 1.0, "scenario": "ground", "baseline_faults": [], "post_faults": []},
    "degradation": {"apply": False},
    "satellite_overrides": {}, "profile_overrides": {},
}

def degraded_post_faults(n: int) -> list[dict]:
    """Degraded demo: simultaneous battery overheating + excessive vibration + sensor spikes,
    starting at 40 % of the post-test record and lasting 24 % of it."""
    return [{"fault_type": "multiple", "start_index": int(0.40 * n), "duration_samples": max(10, int(0.24 * n)),
             "severity": "critical"}]


def build_options(scenario: str, options: dict | None) -> dict:
    opts = deep_merge(deep_merge(DEFAULT_OPTIONS, {}), options or {})
    if scenario == "degraded":
        opts["degradation"] = {**opts.get("degradation", {}), "apply": True}
        if not opts["telemetry"].get("post_faults"):
            opts["telemetry"]["post_faults"] = degraded_post_faults(int(opts["telemetry"]["n_samples"]))
    t = opts["telemetry"]
    if not 300 <= int(t["n_samples"]) <= 50_000:
        raise ValueError("telemetry.n_samples per phase must be within 300 .. 50,000")
    if not 0.1 <= float(t["dt_s"]) <= 60:
        raise ValueError("telemetry.dt_s must be within 0.1 .. 60 s")
    if t["scenario"] not in ("ground", "orbit"):
        raise ValueError("telemetry.scenario must be 'ground' or 'orbit'")
    return opts


def create_campaign(name: str, scenario: str = "healthy", seed: int = 42, satellite_id: str | None = None,
                    options: dict | None = None, kind: str = "qualification") -> Campaign:
    if scenario not in ("healthy", "degraded", "custom"):
        raise ValueError("scenario must be healthy, degraded or custom")
    if not 0 <= int(seed) < 2 ** 31:
        raise ValueError("seed must be a non-negative 31-bit integer")
    seed_reference_data()
    sat_id = satellite_id or load_satellite_config(current_app.config["CONFIG_DIR"])["satellite"]["id"]
    if db.session.get(Satellite, sat_id) is None:
        raise LookupError(f"Satellite {sat_id} does not exist")
    opts = build_options(scenario, options) if kind == "qualification" else (options or {})
    n = (Campaign.query.count() or 0) + 1
    code = f"CMP-{utcnow().strftime('%Y%m%d')}-{n:04d}"
    while Campaign.query.filter_by(code=code).first():
        n += 1
        code = f"CMP-{utcnow().strftime('%Y%m%d')}-{n:04d}"
    c = Campaign(code=code, satellite_id=sat_id, name=name.strip()[:120] or code, kind=kind, scenario=scenario,
                 telemetry_scenario=opts.get("telemetry", {}).get("scenario", "ground"), seed=int(seed),
                 options=jsonable(opts), status="PENDING", stage_total=len(STAGES) if kind == "qualification" else 1)
    db.session.add(c)
    db.session.commit()
    return c


class CampaignRunner:
    def __init__(self, campaign_id: int):
        self.cid = campaign_id
        self.ctx: dict = {}

    # ----------------------------------------------------------------- framework
    @property
    def c(self) -> Campaign:
        return db.session.get(Campaign, self.cid)

    def run(self) -> str:
        c = self.c
        if c is None:
            raise LookupError(f"Campaign {self.cid} not found")
        if c.status == "RUNNING":
            raise RuntimeError("Campaign is already running")
        if c.status == "COMPLETED":
            raise RuntimeError("Campaign already completed; create a new campaign to re-run")
        CampaignStage.query.filter_by(campaign_id=c.id).delete()
        for i, name in enumerate(STAGES, start=1):
            db.session.add(CampaignStage(campaign_id=c.id, stage_index=i, name=name, status="PENDING"))
        c.status, c.started_at, c.finished_at, c.error_message = "RUNNING", utcnow(), None, None
        c.stage_index, c.progress_pct = 0, 0.0
        db.session.commit()
        fns = [getattr(self, f"s{i:02d}") for i in range(1, len(STAGES) + 1)]
        for i, (name, fn) in enumerate(zip(STAGES, fns), start=1):
            st = CampaignStage.query.filter_by(campaign_id=self.cid, stage_index=i).one()
            st.status, st.started_at = "RUNNING", utcnow()
            c = self.c
            c.current_stage, c.stage_index = name, i
            db.session.commit()
            t0 = time.perf_counter()
            try:
                msg = fn()
                st = CampaignStage.query.filter_by(campaign_id=self.cid, stage_index=i).one()
                st.status, st.finished_at = "COMPLETED", utcnow()
                st.duration_s, st.message = time.perf_counter() - t0, (msg or "")[:2000]
                c = self.c
                c.progress_pct = round(100 * i / len(STAGES), 2)
                db.session.commit()
            except Exception as exc:  # noqa: BLE001 - every failure is recorded, never swallowed
                db.session.rollback()
                current_app.logger.exception("Campaign %s failed at stage %d (%s)", self.cid, i, name)
                st = CampaignStage.query.filter_by(campaign_id=self.cid, stage_index=i).one()
                st.status, st.finished_at, st.duration_s = "FAILED", utcnow(), time.perf_counter() - t0
                st.message = f"{type(exc).__name__}: {exc}"[:2000]
                c = self.c
                c.status, c.finished_at = "FAILED", utcnow()
                c.error_message = f"Stage {i} '{name}' failed: {type(exc).__name__}: {exc}\n" + \
                    traceback.format_exc(limit=4)[-1500:]
                db.session.commit()
                return "FAILED"
        c = self.c
        c.status, c.finished_at, c.progress_pct = "COMPLETED", utcnow(), 100.0
        db.session.commit()
        return "COMPLETED"

    # ----------------------------------------------------------------- stages 1-4: configuration
    def s01(self):
        c = self.c
        sat = db.session.get(Satellite, c.satellite_id)
        self.ctx["sat_row"] = sat
        return f"Satellite {sat.id} ({sat.name}) selected"

    def s02(self):
        c = self.c
        base = db.session.get(Satellite, c.satellite_id).config
        cfg = validate_satellite(deep_merge(base, c.options.get("satellite_overrides")))
        c.satellite_snapshot = jsonable(cfg)
        self.ctx["sat_cfg"] = cfg
        return "Satellite configuration validated and snapshotted"

    def s03(self):
        c = self.c
        lim = validate_sensor_limits(load_sensor_limits(current_app.config["CONFIG_DIR"]))
        c.sensor_limits_snapshot = jsonable(lim)
        self.ctx["limits_cfg"] = lim
        return f"{len(lim['sensors'])} sensor definitions snapshotted"

    def s04(self):
        c = self.c
        prof = validate_profile(deep_merge(load_qualification_profile(current_app.config["CONFIG_DIR"]),
                                           c.options.get("profile_overrides")))
        deg = c.options.get("degradation", {})
        if deg.get("apply"):
            prof["degradation"] = {**prof.get("degradation", {}), **{k: v for k, v in deg.items() if k != "apply"}}
        c.qualification_snapshot = jsonable(prof)
        self.ctx["profile"] = prof
        return f"Profile '{prof.get('profile_name')}' with {len(prof['criteria'])} criteria snapshotted"

    # ----------------------------------------------------------------- telemetry helpers
    def _gen(self, phase, faults, seed_offset, start):
        c = self.c
        t = c.options["telemetry"]
        scen = t["scenario"]
        limits = sensor_limits_for(self.ctx["limits_cfg"], scen)
        p = SimParams(n_samples=int(t["n_samples"]), dt_s=float(t["dt_s"]), seed=c.seed + seed_offset,
                      scenario=scen, phase=phase, start_time=start)
        raw, truth, mask = generate_telemetry(p, limits, faults)
        self.ctx[phase] = {"raw": raw, "truth": truth, "mask": mask, "params": p}
        return f"{len(raw)} samples x {len(SENSORS)} sensors ({scen}), {len(truth)} injected fault event(s)"

    def _archive(self, phase):
        c = self.c
        d = self.ctx[phase]
        batch = arch.store_raw_batch(c, phase, d["raw"], "synthetic", d["params"].scenario, d["params"].seed,
                                     d["params"].dt_s)
        arch.store_ground_truth(c, phase, d["truth"])
        d["batch_id"] = batch.id
        return f"Batch {batch.id}: {batch.record_count} raw records archived (checksum {batch.checksum[:12]}...)"

    def _preprocess(self, phase):
        c = self.c
        d = self.ctx[phase]
        res = analyse(d["raw"], self.ctx["limits_cfg"], c.options["telemetry"]["scenario"], d["mask"], d["truth"])
        d["res"] = res
        batch = db.session.get(arch.TelemetryBatch, d["batch_id"])
        arch.store_processed(c, batch, phase, processed_long(res))
        log = res["pre"]["log"]
        return f"{len(log)} preprocessing actions logged; " + "; ".join(
            f"{x['step']}:{x.get('sensor', '')}:{x['count']}" for x in log[:6])

    def _detect(self, phase):
        c = self.c
        res = self.ctx[phase]["res"]
        arch.store_anomalies(c, phase, res["events"])
        arch.store_evaluation(c, phase, res["evaluation"])
        iso = res["isolation"]
        arch.store_health(c, phase, res["pre"]["meta"], res["health"]["overall"], res["health"]["reasons"],
                          None if iso is None else iso["score"])
        by = {}
        for e in res["events"]:
            by[e["method"]] = by.get(e["method"], 0) + 1
        return f"{len(res['events'])} anomaly events {by}; functional status {res['functional']['status']}"

    # ----------------------------------------------------------------- stages 5-9: baseline telemetry
    def s05(self):
        return self._gen("baseline", self.c.options["telemetry"].get("baseline_faults", []), 0, EPOCH)

    def s06(self):
        return self._archive("baseline")

    def s07(self):
        return self._preprocess("baseline")

    def s08(self):
        return self._detect("baseline")

    def s09(self):
        f = self.ctx["baseline"]["res"]["functional"]
        self.ctx["initial_functional"] = f
        return f"Initial functional status: {f['status']} {f['counts']}"

    # ----------------------------------------------------------------- stages 10-16: structural (pre)
    def s10(self):
        b = eng.structural_bundle(self.ctx["sat_cfg"], self.ctx["profile"])
        self.ctx["pre"] = b
        m = b["mass"]
        warn = b["geometry"]["warnings"]
        return (f"Total mass {m['total_mass_kg']:.4f} kg (target {m['target_mass_kg']} kg, "
                f"{m['mass_deviation_pct']:+.1f} %), CG z = {m['cg_m'][2]*1000:.1f} mm; geometry warnings: {len(warn)}")

    def s11(self):
        st = self.ctx["pre"]["stress"]
        k = self.ctx["pre"]["stiffness"]
        return (f"k_axial {k['k_axial_N_m']:.3e} N/m, k_tip_x {k['k_tip_x_N_m']:.3e} N/m; combined stress "
                f"{st['combined_stress_pa']/1e6:.2f} MPa, FoS {st['factor_of_safety']:.2f}")

    def s12(self):
        b = self.ctx["pre"]
        model = arch.store_structural(self.c, "pre", b["mass"], b["stiffness"], b["stress"], b["modal"],
                                      {"benchmark": b["modal"]["benchmark"], "sdof_comparison": b["modal"]["sdof_comparison"],
                                       "geometry_warnings": b["geometry"]["warnings"]})
        self.ctx["pre_model_id"] = model.id
        ch = b["modal"]["checks"]
        if not (ch["all_frequencies_positive"] and ch["M_positive_definite"] and ch["max_residual"] < 1e-6):
            raise RuntimeError(f"Modal analysis validation failed: {ch}")
        return "Modes: " + ", ".join(f"{m['frequency_hz']:.1f} Hz ({m['mode_type']})" for m in b["modal"]["modes"][:4])

    def s13(self):
        sw = eng.sine_sweep(self.ctx["pre"], self.ctx["profile"])
        self.ctx["sweep_pre"] = sw
        s = sw["summary"]
        return (f"Peak transmissibility {s['max_transmissibility']:.2f} at {s['frequency_at_peak_hz']:.1f} Hz; "
                f"peak abs accel {s['peak_abs_accel_g']:.2f} g")

    def s14(self):
        rv = eng.random_vibration(self.ctx["pre"], self.ctx["profile"])
        self.ctx["random"] = rv
        s = rv["summary"]
        if abs(s["input_rms_error_pct"]) > 2.0:
            raise RuntimeError(f"Generated random input RMS deviates {s['input_rms_error_pct']:.2f} % from target")
        return (f"Input {s['input_rms_g']:.3f} grms (target {s['target_rms_g']:.3f}); response {s['response_rms_g']:.2f} "
                f"grms (analytical {s['response_rms_analytical_g']:.2f}); 3-sigma {s['response_3sigma_g']:.1f} g")

    def s15(self):
        fft = eng.fft_analysis(self.ctx["random"], self.ctx["pre"]["modal"])
        self.ctx["fft"] = fft
        fv = eng.free_vibration(self.ctx["pre"], self.ctx["profile"], self.ctx["profile"]["sine_sweep"]["axis"])
        self.ctx["free"] = fv
        pk = fft["summary"]["peaks"]
        return ("FFT peaks: " + ", ".join(f"{p['frequency_hz']:.1f} Hz ({p['classification']})" for p in pk) +
                f"; free-vibration max error {fv['summary']['max_abs_error_m']:.2e} m")

    def s16(self):
        c = self.c
        model = db.session.get(arch.StructuralModel, self.ctx["pre_model_id"])
        prof = self.ctx["profile"]
        fv = self.ctx["free"]
        units = {"time_s": "s", "base_accel": "m/s^2", "rel_disp": "m", "rel_vel": "m/s", "abs_accel": "m/s^2"}
        r1 = arch.store_vibration_run(c, model, "free", "pre", prof["sine_sweep"]["axis"], fv["summary"]["fs_hz"],
                                      {"time_s": fv["t"], "base_accel": np.zeros_like(fv["t"]), "rel_disp": fv["x_num"],
                                       "rel_vel": fv["v_num"], "abs_accel": fv["a_num"]}, units,
                                      {"type": "initial conditions", "x0_m": fv["summary"]["x0_m"],
                                       "v0_m_s": fv["summary"]["v0_m_s"]}, fv["summary"])
        sw = self.ctx["sweep_pre"]
        td = sw["time"]
        r2 = arch.store_vibration_run(c, model, "sine_sweep", "pre", sw["axis"], sw["summary"]["time_domain"]["fs_hz"],
                                      {"time_s": td["t"], "base_accel": td["base_m_s2"],
                                       "rel_disp": td["relative_displacement_m"], "rel_vel": td["relative_velocity_m_s"],
                                       "abs_accel": td["absolute_acceleration_m_s2"], "inst_freq_hz": td["inst_freq_hz"]},
                                      units, prof["sine_sweep"], _strip(sw["summary"]))
        rv = self.ctx["random"]
        r3 = arch.store_vibration_run(c, model, "random", "pre", rv["axis"], rv["summary"]["fs_hz"],
                                      {"time_s": rv["t"], "base_accel": rv["base_m_s2"],
                                       "rel_disp": rv["relative_displacement_m"], "rel_vel": rv["relative_velocity_m_s"],
                                       "abs_accel": rv["absolute_acceleration_m_s2"]}, units, prof["random_vibration"],
                                      {**rv["summary"], "fft": self.ctx["fft"]["summary"]})
        self.ctx["run_ids"] = [r1.id, r2.id, r3.id]
        return f"Vibration runs archived: free #{r1.id} ({r1.storage}), sine #{r2.id} ({r2.storage}), random #{r3.id} ({r3.storage})"

    # ----------------------------------------------------------------- stages 17-19: degradation and post-test structure
    def s17(self):
        c = self.c
        deg = self.ctx["profile"].get("degradation", {})
        if c.options.get("degradation", {}).get("apply"):
            sf = float(deg.get("stiffness_factor", 1.0))
            zr = float(deg.get("damping_ratio", self.ctx["sat_cfg"]["damping"]["modal_damping_ratio"]))
            self.ctx["degradation"] = {"applied": True, "stiffness_factor": sf, "damping_ratio": zr,
                                       "note": deg.get("note", "")}
            return f"Hypothetical degradation applied: stiffness x {sf:g}, damping ratio {zr:g}"
        self.ctx["degradation"] = {"applied": False, "stiffness_factor": 1.0,
                                   "damping_ratio": self.ctx["sat_cfg"]["damping"]["modal_damping_ratio"]}
        return "No degradation configured (healthy scenario): structural properties unchanged"

    def s18(self):
        d = self.ctx["degradation"]
        b = eng.structural_bundle(self.ctx["sat_cfg"], self.ctx["profile"], d["stiffness_factor"], d["damping_ratio"])
        self.ctx["post"] = b
        model = arch.store_structural(self.c, "post", b["mass"], b["stiffness"], b["stress"], b["modal"],
                                      {"degradation": d})
        self.ctx["post_model_id"] = model.id
        return "Post-test modes: " + ", ".join(f"{m['frequency_hz']:.1f} Hz" for m in b["modal"]["modes"][:4])

    def s19(self):
        sw = eng.sine_sweep(self.ctx["post"], self.ctx["profile"],
                            {"damping_ratio": self.ctx["degradation"]["damping_ratio"]}, time_domain=False)
        self.ctx["sweep_post"] = sw
        f = sw["frequencies_hz"]
        model = db.session.get(arch.StructuralModel, self.ctx["post_model_id"])
        prof = self.ctx["profile"]
        # Steady-state FRF archived as a frequency-domain run (sample axis = frequency points)
        arch.store_vibration_run(self.c, model, "sine_sweep", "post", sw["axis"], float(prof["sine_sweep"]["fs_hz"]),
                                 {"time_s": np.arange(len(f)) / float(prof["sine_sweep"]["fs_hz"]),
                                  "base_accel": np.full(len(f), sw["summary"]["amplitude_g"] * G0),
                                  "rel_disp": sw["rel_disp_m"], "abs_accel": sw["abs_accel_m_s2"],
                                  "frequency_hz": f},
                                 {"note": "frequency-domain record: rows are sweep frequency points",
                                  "rel_disp": "m (amplitude)", "abs_accel": "m/s^2 (amplitude)"},
                                 prof["sine_sweep"], _strip(sw["summary"]))
        s = sw["summary"]
        return f"Post-test peak transmissibility {s['max_transmissibility']:.2f} at {s['frequency_at_peak_hz']:.1f} Hz"

    # ----------------------------------------------------------------- stages 20-22: post-test telemetry
    def s20(self):
        t = self.c.options["telemetry"]
        start = EPOCH + pd.Timedelta(seconds=int(t["n_samples"]) * float(t["dt_s"]) + 7200)
        msg = self._gen("post_test", t.get("post_faults", []), 1, start)
        return msg + "; " + self._archive("post_test")

    def s21(self):
        return self._preprocess("post_test")

    def s22(self):
        return self._detect("post_test")

    # ----------------------------------------------------------------- stages 23-25: comparison, qualification
    def s23(self):
        pre, post = self.ctx["pre"]["modal"], self.ctx["post"]["modal"]
        cmp_ = compare_modes(pre, post, n=min(4, len(pre["modes"])))
        sp, so = self.ctx["sweep_pre"]["summary"], self.ctx["sweep_post"]["summary"]
        self.ctx["comparison"] = {
            "modes": cmp_, "max_abs_shift_pct": max(abs(m["shift_pct"]) for m in cmp_),
            "resonance": {"pre_hz": sp["frequency_at_peak_hz"], "post_hz": so["frequency_at_peak_hz"],
                          "pre_transmissibility": sp["max_transmissibility"],
                          "post_transmissibility": so["max_transmissibility"],
                          "pre_peak_g": sp["peak_abs_accel_g"], "post_peak_g": so["peak_abs_accel_g"]},
            "telemetry": {"initial": self.ctx["baseline"]["res"]["functional"],
                          "final": self.ctx["post_test"]["res"]["functional"]},
            "formula": "shift % = 100 (f_post - f_pre) / f_pre; modes paired by maximum MAC",
        }
        return "Frequency shifts: " + ", ".join(f"mode {m['pre_mode']}: {m['shift_pct']:+.2f} % (MAC {m['mac']:.3f})"
                                                for m in cmp_)

    def _metrics(self):
        pre, post = self.ctx["pre"], self.ctx["post"]
        rv = self.ctx["random"]["summary"]
        sp, so = self.ctx["sweep_pre"]["summary"], self.ctx["sweep_post"]["summary"]
        rel_3s = 3 * rv["rel_disp_rms_m"]
        evidence = {
            "modal_pre": pre["modal"]["checks"]["max_residual"] < 1e-6,
            "modal_post": post["modal"]["checks"]["max_residual"] < 1e-6,
            "sine_pre": sp["max_transmissibility"] > 0, "sine_post": so["max_transmissibility"] > 0,
            "random_input_rms_within_2pct": abs(rv["input_rms_error_pct"]) <= 2.0,
            "random_response_time_vs_analytical_within_5pct":
                abs(rv["response_rms_g"] - rv["response_rms_analytical_g"]) / rv["response_rms_analytical_g"] <= 0.05,
            "telemetry_baseline": self.ctx["baseline"]["res"]["functional"]["samples"] > 0,
            "telemetry_post": self.ctx["post_test"]["res"]["functional"]["samples"] > 0,
        }
        self.ctx["evidence"] = evidence
        return {
            "first_natural_frequency_hz": min(pre["modal"]["first_frequency_hz"], post["modal"]["first_frequency_hz"]),
            "max_relative_displacement_mm": 1000 * max(sp["max_rel_disp_m"], so["max_rel_disp_m"], rel_3s),
            "max_absolute_acceleration_g": max(sp["peak_abs_accel_g"], so["peak_abs_accel_g"], rv["response_3sigma_g"]),
            "max_stress_mpa": max(pre["stress"]["combined_stress_pa"], post["stress"]["combined_stress_pa"]) / 1e6,
            "min_factor_of_safety": min(pre["stress"]["factor_of_safety"], post["stress"]["factor_of_safety"]),
            "max_abs_frequency_shift_pct": self.ctx["comparison"]["max_abs_shift_pct"],
            "initial_functional_status": self.ctx["baseline"]["res"]["functional"]["status"],
            "final_functional_status": self.ctx["post_test"]["res"]["functional"]["status"],
            "evidence_complete": True if all(evidence.values()) else None,
        }

    def s24(self):
        metrics = self._metrics()
        q = evaluate(metrics, self.ctx["profile"]["criteria"])
        q["metrics"] = metrics
        q["evidence"] = self.ctx["evidence"]
        q["metric_definitions"] = {
            "max_relative_displacement_mm": "max(sine steady-state pre/post, random 3-sigma) at response node",
            "max_absolute_acceleration_g": "max(sine steady-state pre/post, random 3-sigma) at response node",
            "max_stress_mpa": "equivalent quasi-static combined rail stress",
            "first_natural_frequency_hz": "min(first pre-test, first post-test) reduced-order mode",
        }
        self.ctx["qualification"] = q
        arch.store_qualification(self.c, q)
        return f"{q['title']}: {q['overall']} {q['counts']}"

    def s25(self):
        c = self.c
        pre, post = self.ctx["pre"], self.ctx["post"]
        rv = self.ctx["random"]["summary"]
        bl, pt = self.ctx["baseline"]["res"], self.ctx["post_test"]["res"]
        c.summary = jsonable({
            "satellite_id": c.satellite_id, "total_mass_kg": pre["mass"]["total_mass_kg"],
            "target_mass_kg": pre["mass"]["target_mass_kg"], "mass_deviation_pct": pre["mass"]["mass_deviation_pct"],
            "cg_m": pre["mass"]["cg_m"], "first_frequency_pre_hz": pre["modal"]["first_frequency_hz"],
            "first_frequency_post_hz": post["modal"]["first_frequency_hz"],
            "modes_pre": [{k: m[k] for k in ("mode", "frequency_hz", "mode_type")} for m in pre["modal"]["modes"]],
            "modes_post": [{k: m[k] for k in ("mode", "frequency_hz", "mode_type")} for m in post["modal"]["modes"]],
            "max_abs_frequency_shift_pct": self.ctx["comparison"]["max_abs_shift_pct"],
            "comparison": self.ctx["comparison"], "degradation": self.ctx["degradation"],
            "stress": {k: pre["stress"][k] for k in ("combined_stress_pa", "factor_of_safety", "margin_of_safety",
                                                      "static_disp_tip_m")},
            "sine_pre": _strip(self.ctx["sweep_pre"]["summary"]), "sine_post": _strip(self.ctx["sweep_post"]["summary"]),
            "random": rv, "random_response_rms_g": rv["response_rms_g"], "fft": self.ctx["fft"]["summary"],
            "free_vibration": self.ctx["free"]["summary"],
            "initial_functional_status": bl["functional"]["status"], "final_functional_status": pt["functional"]["status"],
            "functional": {"baseline": bl["functional"], "post_test": pt["functional"]},
            "anomaly_counts": {"baseline": len(bl["events"]), "post_test": len(pt["events"])},
            "evaluation": {"baseline": bl["evaluation"], "post_test": pt["evaluation"]},
            "isolation_forest": bl["isolation_info"], "preprocessing_log": {"baseline": bl["pre"]["log"],
                                                                            "post_test": pt["pre"]["log"]},
            "qualification": {k: v for k, v in self.ctx["qualification"].items()},
            "modal_checks": pre["modal"]["checks"], "benchmark": pre["modal"]["benchmark"],
            "sdof_comparison": pre["modal"]["sdof_comparison"], "geometry_warnings": pre["geometry"]["warnings"],
            "vibration_run_ids": self.ctx["run_ids"],
        })
        return "Campaign summary saved"

    # ----------------------------------------------------------------- stage 26: datasets
    def s26(self):
        c = self.c
        ds = arch.campaign_dir(c, "datasets")
        rs = arch.campaign_dir(c, "results")
        reg = []

        def csv_art(key, title, df, path, units=None, sampling=None):
            write_csv(df, path, metadata(title, c, len(df), units, sampling))
            arch.register_artifact(c, key, "csv", title, path, len(df), {"units": units, "sampling": sampling})
            reg.append(key)

        def json_art(key, title, obj, path):
            write_json(obj, path, metadata(title, c, len(obj) if hasattr(obj, "__len__") else 1))
            arch.register_artifact(c, key, "json", title, path, None)
            reg.append(key)

        units = {s: self.ctx["limits_cfg"]["sensors"][s]["unit"] for s in SENSORS}
        samp = f"{c.options['telemetry']['dt_s']} s"
        for ph in ("baseline", "post_test"):
            d = self.ctx[ph]
            raw = d["raw"].copy()
            csv_art(f"raw_{ph}", f"Raw telemetry ({ph})", raw, ds / "raw" / f"{ph}_raw_telemetry.csv", units, samp)
            csv_art(f"truth_{ph}", f"Ground-truth faults ({ph})", d["truth"], ds / "raw" / f"{ph}_ground_truth_faults.csv")
            csv_art(f"processed_{ph}", f"Processed telemetry ({ph})", processed_wide(d["res"]),
                    ds / "processed" / f"{ph}_processed_telemetry.csv", units, samp)
            ev = pd.DataFrame(d["res"]["events"])
            csv_art(f"anomalies_{ph}", f"Anomaly events ({ph})", ev, ds / "processed" / f"{ph}_anomaly_events.csv")
            rows = []
            for m, e in d["res"]["evaluation"].items():
                if e.get("available"):
                    rows.append({"method": m, **{k: v for k, v in e["per_sample"].items() if k != "confusion_matrix"},
                                 **{k: v for k, v in e["per_event"].items() if k != "per_event"}, "note": e.get("note")})
                else:
                    rows.append({"method": m, "note": e.get("note")})
            csv_art(f"metrics_{ph}", f"Anomaly metrics ({ph})", pd.DataFrame(rows),
                    ds / "processed" / f"{ph}_anomaly_metrics.csv")
        fv = self.ctx["free"]
        csv_art("free_vibration", "Free vibration (SDOF)", pd.DataFrame(
            {"time_s": fv["t"], "x_numerical_m": fv["x_num"], "x_analytical_m": fv["x_ana"], "v_numerical_m_s": fv["v_num"],
             "a_numerical_m_s2": fv["a_num"], "envelope_m": fv["envelope"]}),
            ds / "vibration" / "free_vibration.csv", sampling=f"{fv['summary']['fs_hz']} Hz")
        sp, so = self.ctx["sweep_pre"], self.ctx["sweep_post"]
        csv_art("sine_sweep", "Sine-sweep frequency response (pre/post)", pd.DataFrame(
            {"frequency_hz": sp["frequencies_hz"], "transmissibility_pre": sp["transmissibility"],
             "abs_accel_pre_m_s2": sp["abs_accel_m_s2"], "rel_disp_pre_m": sp["rel_disp_m"],
             "transmissibility_post": so["transmissibility"], "abs_accel_post_m_s2": so["abs_accel_m_s2"],
             "rel_disp_post_m": so["rel_disp_m"]}), ds / "vibration" / "sine_sweep.csv")
        td = sp["time"]
        csv_art("sine_sweep_time", "Sine-sweep time domain (pre)", pd.DataFrame(
            {"time_s": td["t"], "inst_freq_hz": td["inst_freq_hz"], "base_accel_m_s2": td["base_m_s2"],
             "rel_disp_m": td["relative_displacement_m"], "abs_accel_m_s2": td["absolute_acceleration_m_s2"]}),
            ds / "vibration" / "sine_sweep_time.csv", sampling=f"{prof_fs(self.ctx)} Hz")
        rv = self.ctx["random"]
        csv_art("random_vibration", "Random vibration time series", pd.DataFrame(
            {"time_s": rv["t"], "base_accel_m_s2": rv["base_m_s2"], "rel_disp_m": rv["relative_displacement_m"],
             "abs_accel_m_s2": rv["absolute_acceleration_m_s2"]}), ds / "vibration" / "random_vibration.csv",
            sampling=f"{rv['summary']['fs_hz']} Hz")
        fft = self.ctx["fft"]
        csv_art("fft_spectrum", "FFT amplitude spectrum", pd.DataFrame(
            {"frequency_hz": fft["f_hz"], "response_amp_m_s2": fft["response_amp_m_s2"],
             "input_amp_m_s2": fft["input_amp_m_s2"]}), ds / "vibration" / "fft_spectrum.csv")
        p = rv["psd"]
        csv_art("psd_results", "PSD results (Welch + analytical)", pd.DataFrame(
            {"frequency_hz": p["f_hz"], "target_g2_hz": p["target_si"] / G0 ** 2, "input_g2_hz": p["input_si"] / G0 ** 2,
             "response_g2_hz": p["response_si"] / G0 ** 2, "response_analytical_g2_hz": p["response_analytical_si"] / G0 ** 2,
             "rel_disp_m2_hz": p["rel_disp_m2_hz"]}), ds / "vibration" / "psd_results.csv")
        mrows = [{"model": lab, "mode": m["mode"], "frequency_hz": m["frequency_hz"], "mode_type": m["mode_type"],
                  "eff_mass_frac_x": m["effective_mass_fraction"]["X"], "eff_mass_frac_y": m["effective_mass_fraction"]["Y"],
                  "eff_mass_frac_z": m["effective_mass_fraction"]["Z"], "residual": m["residual"]}
                 for lab in ("pre", "post") for m in self.ctx[lab]["modal"]["modes"]]
        csv_art("modal_frequencies", "Modal frequencies (pre/post)", pd.DataFrame(mrows),
                ds / "vibration" / "modal_frequencies.csv")
        csv_art("pre_post_comparison", "Pre/post frequency comparison", pd.DataFrame(self.ctx["comparison"]["modes"]),
                ds / "vibration" / "pre_post_comparison.csv")
        pre = self.ctx["pre"]
        csv_art("mass_properties", "Mass properties / budget", pd.DataFrame([
            {k: (v if not isinstance(v, list) else ";".join(f"{x:.6g}" for x in v)) for k, v in b.items()}
            for b in pre["mass"]["budget"]]), rs / "calculations" / "mass_properties.csv", {"mass_kg": "kg", "volume_m3": "m^3"})
        json_art("structural_calculations", "Structural calculations", {
            "mass": {k: pre["mass"][k] for k in ("total_mass_kg", "structural_mass_kg", "structural_fraction", "cg_m",
                                                 "inertia_kgm2", "target_mass_kg", "mass_deviation_pct")},
            "calculations": pre["mass"]["calculations"] + pre["stiffness"]["calculations"] + pre["stress"]["calculations"],
            "section": pre["stiffness"]["section"], "sdof": pre["stiffness"]["sdof"],
            "stress": {k: v for k, v in pre["stress"].items() if k != "calculations"},
            "modal_pre": public(pre["modal"]), "modal_post": public(self.ctx["post"]["modal"])},
            rs / "calculations" / "structural_calculations.json")
        json_art("qualification_results", "Qualification results", self.ctx["qualification"],
                 rs / "calculations" / "qualification_results.json")

        g = rs / "graphs"
        graphs = []
        lim = sensor_limits_for(self.ctx["limits_cfg"], c.options["telemetry"]["scenario"])
        for ph in ("baseline", "post_test"):
            r = self.ctx[ph]["res"]
            graphs.append((f"graph_telemetry_{ph}", f"Telemetry overview ({ph})",
                           gg.telemetry_overview(r["pre"]["meta"], r["pre"]["valid"], lim, r["health"]["overall"],
                                                 f"Telemetry ({ph})", g / f"telemetry_{ph}.png", r["events"])))
            graphs.append((f"graph_timeline_{ph}", f"Anomaly timeline ({ph})",
                           gg.anomaly_timeline(r["events"], len(r["pre"]["meta"]), r["dt"], g / f"anomaly_timeline_{ph}.png",
                                               f"Anomaly timeline ({ph})")))
            if any(v.get("available") for v in r["evaluation"].values()):
                graphs.append((f"graph_metrics_{ph}", f"Algorithm comparison ({ph})",
                               gg.algorithm_comparison(r["evaluation"], g / f"algorithm_comparison_{ph}.png")))
        graphs += [
            ("graph_mass_budget", "Mass budget", gg.mass_budget(pre["mass"]["budget"], g / "mass_budget.png")),
            ("graph_mode_shapes", "Mode shapes", gg.mode_shapes(pre["modal"], g / "mode_shapes.png")),
            ("graph_frf", "Sine-sweep transmissibility", gg.frf_compare(sp, so, g / "sine_sweep_frf.png")),
            ("graph_random_psd", "Random PSD", gg.random_psd(rv, g / "random_psd.png")),
            ("graph_free_vibration", "Free vibration", gg.free_vibration_plot(fv, g / "free_vibration.png")),
            ("graph_fft", "FFT spectrum", gg.fft_plot(fft, g / "fft_spectrum.png")),
            ("graph_random_time", "Random vibration time history", gg.time_traces(
                rv["t"], {"base [g]": rv["base_m_s2"] / G0, "abs resp [g]": rv["absolute_acceleration_m_s2"] / G0,
                          "rel disp [um]": rv["relative_displacement_m"] * 1e6}, g / "random_time.png",
                "Random vibration time history (response node)")),
            ("graph_sine_time", "Sine-sweep time history", gg.time_traces(
                td["t"], {"base [g]": td["base_m_s2"] / G0, "abs resp [g]": td["absolute_acceleration_m_s2"] / G0},
                g / "sine_time.png", "Fast illustrative sine sweep (time domain)")),
        ]
        for key, title, path in graphs:
            arch.register_artifact(c, key, "png", title, path)
        self.ctx["graphs"] = {k: p for k, _, p in graphs}
        return f"{len(reg)} datasets and {len(graphs)} graphs written under datasets/ and results/campaigns/{c.code}"

    def s27(self):
        from app.reports.pdf_generator import build_report
        c = self.c
        path = arch.campaign_dir(c, "results") / "reports" / f"{c.code}_report.pdf"
        build_report(c, self.ctx, path)
        arch.register_artifact(c, "report_pdf", "pdf", "Engineering report (PDF)", path)
        return f"PDF report generated ({path.stat().st_size/1024:.0f} KiB)"


def prof_fs(ctx):
    return ctx["profile"]["sine_sweep"]["fs_hz"]


def _strip(summary: dict) -> dict:
    return {k: v for k, v in summary.items() if not isinstance(v, np.ndarray)}
