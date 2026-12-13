"""Campaign engineering report (ReportLab). Every number comes from the campaign context / archive."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from app.structural.qualification import DISCLAIMER
from app.utils.serialization import iso_utc, utcnow

TITLE = "Satellite Health-Telemetry Database and Structural Vibration Analysis for a Small-Satellite Bus Qualification Campaign"
ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=13.5, textColor=colors.HexColor("#0b2545"), spaceBefore=6)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=11, textColor=colors.HexColor("#13315c"))
BODY = ParagraphStyle("B", parent=ss["BodyText"], fontSize=8.8, leading=11.5)
SMALL = ParagraphStyle("S", parent=BODY, fontSize=7.4, leading=9.2)
CELL = ParagraphStyle("C", parent=BODY, fontSize=7.2, leading=8.6)


def _f(v, d=4):
    if v is None:
        return "n/a"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int,)):
        return str(v)
    if isinstance(v, float):
        if v != 0 and (abs(v) < 1e-3 or abs(v) >= 1e5):
            return f"{v:.{d - 1}e}"
        return f"{v:.{d}g}"
    return str(v)


def _table(rows, widths=None, header=True, zebra=True):
    data = [[Paragraph(str(c), CELL) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#9aa5b1")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#13315c")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    if zebra:
        for i in range(1 if header else 0, len(rows)):
            if i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#eef2f7")))
    t.setStyle(TableStyle(st))
    return t


def _img(path, width=170 * mm):
    if path is None or not Path(path).exists():
        return Paragraph("<i>Graph unavailable (not generated).</i>", BODY)
    from reportlab.lib.utils import ImageReader
    iw, ih = ImageReader(str(path)).getSize()
    return Image(str(path), width=width, height=width * ih / iw)


def _calc_rows(calcs, cats):
    rows = [["Quantity", "Formula", "Substitution", "Result", "Unit", "Assumption"]]
    for c in calcs:
        if c["category"] in cats:
            rows.append([c["name"], c["formula"], c["substitution"], _f(c["value"], 5), c["unit"], c["assumption"]])
    return rows


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#5c677d"))
    canvas.drawString(15 * mm, 10 * mm, "SatQual — Simulated Qualification Assessment (synthetic data, educational assumptions)")
    canvas.drawRightString(195 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_report(campaign, ctx: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f"SatQual report {campaign.code}", author="SatQual")
    g = ctx.get("graphs", {})
    pre, post = ctx["pre"], ctx["post"]
    sat = ctx["sat_cfg"]
    q = ctx["qualification"]
    rv = ctx["random"]["summary"]
    sp, so = ctx["sweep_pre"]["summary"], ctx["sweep_post"]["summary"]
    bl, pt = ctx["baseline"]["res"], ctx["post_test"]["res"]
    S = []
    W = 180 * mm

    # 1-3 cover
    S += [Spacer(1, 30 * mm), Paragraph("SatQual", ParagraphStyle("T", parent=H1, fontSize=28, alignment=TA_CENTER)),
          Spacer(1, 6 * mm), Paragraph(TITLE, ParagraphStyle("T2", parent=H2, fontSize=13, alignment=TA_CENTER, leading=17)),
          Spacer(1, 4 * mm), Paragraph("Small-Satellite Health Monitoring and Structural Qualification Platform",
                                       ParagraphStyle("T3", parent=BODY, alignment=TA_CENTER)),
          Spacer(1, 14 * mm),
          _table([["Campaign", campaign.code], ["Name", campaign.name], ["Satellite", f"{sat['satellite']['id']} — {sat['satellite']['name']}"],
                  ["Scenario", f"{campaign.scenario} (telemetry: {campaign.telemetry_scenario})"],
                  ["Seed", str(campaign.seed)], ["Generated (UTC)", iso_utc(utcnow())],
                  ["Overall result", f"Simulated Qualification Assessment: <b>{q['overall']}</b>"]],
                 [45 * mm, 120 * mm], header=False),
          Spacer(1, 10 * mm), Paragraph(DISCLAIMER, SMALL),
          Paragraph("All telemetry in this report is SYNTHETIC (software-generated). Numerical values are model predictions, "
                    "not experimental evidence.", SMALL), PageBreak()]

    # 4 executive summary
    m = pre["mass"]
    S += [Paragraph("1. Executive summary", H1), Paragraph(
        f"The {sat['satellite']['name']} reference 3U structure has a calculated mass of {m['total_mass_kg']:.3f} kg "
        f"({m['mass_deviation_pct']:+.1f} % vs. the {m['target_mass_kg']} kg target). The reduced-order model predicts a first "
        f"natural frequency of {pre['modal']['first_frequency_hz']:.1f} Hz ({pre['modal']['modes'][0]['mode_type']}). "
        f"Under the educational random-vibration profile ({rv['input_rms_g']:.2f} grms input) the response node reaches "
        f"{rv['response_rms_g']:.2f} grms (3-sigma {rv['response_3sigma_g']:.1f} g). The largest pre/post modal frequency shift is "
        f"{ctx['comparison']['max_abs_shift_pct']:.2f} %. Functional telemetry: initial {bl['functional']['status']}, final "
        f"{pt['functional']['status']}. Overall Simulated Qualification Assessment: <b>{q['overall']}</b> "
        f"({q['counts']['PASS']} pass, {q['counts']['FAIL']} fail, {q['counts']['INCONCLUSIVE']} inconclusive).", BODY)]

    # 5-7 specs, geometry, material
    gm, mat = sat["geometry"], sat["material"]
    S += [Paragraph("2. Satellite specifications and structural geometry", H1),
          _table([["Parameter", "Value"], ["Envelope (W x D x H)", f"{gm['width_m']*1e3:.1f} x {gm['depth_m']*1e3:.1f} x {gm['height_m']*1e3:.1f} mm"],
                  ["Rails", f"4 x solid square {gm['rail']['side_m']*1e3:.1f} mm, full height"],
                  ["End plates", f"{gm['end_plate_thickness_m']*1e3:.2f} mm, envelope minus rail corner cut-outs"],
                  ["Internal plates", f"{len(gm['internal_plates']['z_positions_m'])} x {gm['internal_plates']['thickness_m']*1e3:.2f} mm at z = "
                                      + ", ".join(f"{z*1e3:.0f}" for z in gm['internal_plates']['z_positions_m']) + " mm"],
                  ["Mounting", sat.get("mounting", {}).get("condition", "fixed_base")],
                  ["Modal damping ratio", _f(sat["damping"]["modal_damping_ratio"])],
                  ["Geometry warnings", "; ".join(pre["geometry"]["warnings"]) or "none"]], [55 * mm, 125 * mm]),
          Paragraph("3. Material properties", H2),
          _table([["Material", "Density", "Young's modulus", "Poisson's ratio", "Yield strength", "Source"],
                  [mat["name"], f"{mat['density_kg_m3']:g} kg/m^3", f"{mat['youngs_modulus_pa']/1e9:g} GPa",
                   _f(mat["poissons_ratio"]), f"{mat['yield_strength_pa']/1e6:g} MPa", mat.get("source", "")]])]

    # 8-9 mass budget and CG
    rows = [["Item", "Subsystem", "Mass [kg]", "Fraction", "Source", "Centre [mm]"]]
    for b in m["budget"]:
        rows.append([b["name"], b["subsystem"], f"{b['mass_kg']:.4f}", f"{100*b['mass_fraction']:.1f} %", b["mass_source"],
                     ", ".join(f"{v*1e3:.1f}" for v in b["center_m"])])
    rows.append(["TOTAL", "", f"{m['total_mass_kg']:.4f}", "100 %", "", ""])
    S += [PageBreak(), Paragraph("4. Component mass budget", H1), _table(rows, [52 * mm, 20 * mm, 18 * mm, 17 * mm, 35 * mm, 38 * mm]),
          Spacer(1, 3 * mm), _img(g.get("graph_mass_budget"), 150 * mm),
          Paragraph("5. Centre of gravity and inertia", H1),
          _table(_calc_rows(m["calculations"], {"mass", "cg", "inertia"}), [33 * mm, 33 * mm, 42 * mm, 18 * mm, 12 * mm, 42 * mm])]

    # 10-11 stiffness, stress
    st = pre["stress"]
    S += [PageBreak(), Paragraph("6. Stiffness calculations (incl. Level-1 SDOF)", H1),
          _table(_calc_rows(pre["stiffness"]["calculations"], {"section", "stiffness", "sdof"}),
                 [33 * mm, 33 * mm, 42 * mm, 18 * mm, 12 * mm, 42 * mm]),
          Paragraph("7. Stress, factor and margin of safety (equivalent static)", H1),
          _table(_calc_rows(st["calculations"], {"stress", "displacement"}), [33 * mm, 33 * mm, 42 * mm, 18 * mm, 12 * mm, 42 * mm]),
          Paragraph("Omitted effects: " + "; ".join(st["omitted_effects"]) + ".", SMALL)]

    # 12 modal
    md = pre["modal"]
    rows = [["Mode", "Frequency [Hz]", "Type", "Meff X", "Meff Y", "Meff Z", "Residual"]]
    for mo in md["modes"]:
        e = mo["effective_mass_fraction"]
        rows.append([mo["mode"], f"{mo['frequency_hz']:.2f}", mo["mode_type"], f"{e['X']:.3f}", f"{e['Y']:.3f}", f"{e['Z']:.3f}",
                     f"{mo['residual']:.1e}"])
    ch = md["checks"]
    bm = md["benchmark"]
    S += [PageBreak(), Paragraph("8. Modal analysis (reduced-order beam model)", H1),
          Paragraph(md["note"] + f" {md['n_elements']} elements, {md['n_free_dofs']} free DOFs.", BODY), _table(rows),
          Spacer(1, 2 * mm), _table([["Check", "Result"], ["K symmetry (rel.)", _f(ch["K_symmetry_rel_error"])],
                                     ["M positive definite", _f(ch["M_positive_definite"])],
                                     ["Rigid-body modes before constraint (expected 6)", _f(ch["unconstrained_rigid_body_modes"])],
                                     ["Max eigen-residual", _f(ch["max_residual"])],
                                     ["M-orthonormality max error", _f(ch["M_orthonormality_max_error"])],
                                     ["Cantilever benchmark f1 rel. error", _f(bm["relative_error"][0])],
                                     ["Rayleigh SDOF vs FE (X)", f"{md['sdof_comparison']['X']['sdof_hz']:.1f} vs "
                                                                 f"{md['sdof_comparison']['X']['fe_hz']:.1f} Hz"]], [90 * mm, 60 * mm]),
          _img(g.get("graph_mode_shapes"), 165 * mm)]

    # 13-16 telemetry, faults, anomalies, database
    def eval_rows(res):
        r = [["Method", "Accuracy", "Precision", "Recall", "F1", "FPR", "Events det.", "Mean delay [s]"]]
        for meth, e in res["evaluation"].items():
            if not e.get("available"):
                r.append([meth, "n/a", "n/a", "n/a", "n/a", "n/a", "n/a", "n/a"])
                continue
            s, ev = e["per_sample"], e["per_event"]
            r.append([meth, _f(s["accuracy"], 3), _f(s["precision"], 3), _f(s["recall"], 3), _f(s["f1"], 3),
                      _f(s["false_positive_rate"], 3), f"{ev['detected_events']}/{ev['truth_events']}",
                      _f(ev["mean_detection_delay_s"], 3)])
        return r

    tele = campaign.options["telemetry"]
    S += [PageBreak(), Paragraph("9. Telemetry simulation methodology", H1), Paragraph(
        f"Synthetic {tele['scenario']} telemetry, {tele['n_samples']} samples per phase at {tele['dt_s']} s, 11 channels. "
        "First-order thermal nodes, coulomb-counted SOC, OCV-minus-IR battery voltage, illumination-driven solar input, "
        "Gaussian sensor noise and slow temperature-sensor drift. Ground tests: accelerometer reads +1 g on Z; orbit: ~0 g.", BODY),
        Paragraph("10. Fault injection scenarios", H1)]
    for ph, d in (("baseline", ctx["baseline"]), ("post_test", ctx["post_test"])):
        tr = d["truth"]
        if tr.empty:
            S.append(Paragraph(f"{ph}: no faults injected.", BODY))
        else:
            rows = [["Code", "Type", "Sensor", "Start idx", "End idx", "Effect end", "Severity"]]
            rows += [[r.fault_code, r.fault_type, r.sensor_id, r.start_index, r.end_index, r.effect_end_index, r.severity]
                     for r in tr.itertuples()]
            S += [Paragraph(f"{ph}:", BODY), _table(rows)]
    S += [Paragraph("11. Anomaly detection results", H1),
          Paragraph("Metrics are per-sample (any sensor) against synthetic ground truth; events use a tolerance window. "
                    "'n/a' = undefined (zero denominator) or no ground truth.", SMALL),
          Paragraph("Baseline", H2), _table(eval_rows(bl)), Paragraph("Post-test", H2), _table(eval_rows(pt)),
          _img(g.get("graph_telemetry_post_test"), 165 * mm), _img(g.get("graph_timeline_post_test"), 165 * mm),
          _img(g.get("graph_metrics_post_test"), 150 * mm),
          Paragraph("12. Database architecture", H1), Paragraph(
              "SQLite (WAL journaling, foreign keys enforced on every connection, busy timeout) accessed through "
              "Flask-SQLAlchemy with Alembic migrations. 18 normalised tables: satellites, campaigns, campaign_stages, "
              "sensor_definitions, telemetry_batches, raw_telemetry, processed_telemetry, health_samples, ground_truth_faults, "
              "anomaly_events, anomaly_evaluations, structural_models, structural_calculations, modal_results, vibration_runs, "
              "vibration_samples, qualification_results, report_metadata. Raw telemetry is immutable; large vibration "
              "arrays are stored as checksummed compressed NPZ files referenced from vibration_runs.", BODY)]

    # 17-20 vibration
    fv = ctx["free"]["summary"]
    S += [PageBreak(), Paragraph("13. Free vibration", H1),
          _table([["Quantity", "Value"], ["f_n / f_d", f"{fv['fn_hz']:.2f} / {fv['fd_hz']:.2f} Hz"],
                  ["Max |numerical - analytical|", f"{fv['max_abs_error_m']:.3e} m ({fv['max_rel_error']:.2e} rel.)"],
                  ["Damping from log decrement", _f(fv["log_decrement_zeta"])], ["FFT dominant", f"{fv['fft_dominant_hz']:.1f} Hz (res. {fv['fft_resolution_hz']:.1f} Hz)"]],
                 [80 * mm, 80 * mm]), _img(g.get("graph_free_vibration"), 160 * mm),
          Paragraph("14. Sine-sweep analysis", H1),
          _table([["", "Pre-test", "Post-test"], ["Peak transmissibility", _f(sp["max_transmissibility"]), _f(so["max_transmissibility"])],
                  ["Frequency at peak [Hz]", _f(sp["frequency_at_peak_hz"]), _f(so["frequency_at_peak_hz"])],
                  ["Peak abs. acceleration [g]", _f(sp["peak_abs_accel_g"]), _f(so["peak_abs_accel_g"])],
                  ["Max rel. displacement [mm]", _f(sp["max_rel_disp_m"] * 1e3), _f(so["max_rel_disp_m"] * 1e3)],
                  ["Input amplitude", f"{sp['amplitude_g']} g, {sp['f_start_hz']:g}-{sp['f_end_hz']:g} Hz ({sp['sweep_type']})", ""]]),
          _img(g.get("graph_frf"), 160 * mm),
          Paragraph("Time-domain illustration: " + sp["time_domain"]["note"] +
                    f" Peak {sp['time_domain']['peak_abs_accel_g']:.2f} g.", SMALL),
          PageBreak(), Paragraph("15. Random vibration", H1),
          _table([["Quantity", "Value"], ["Breakpoints [Hz, g^2/Hz]", "; ".join(f"({a:g}, {b:g})" for a, b in rv["breakpoints_hz_g2"])],
                  ["Target RMS (exact integral)", f"{rv['target_rms_g']:.4f} g"], ["Generated input RMS", f"{rv['input_rms_g']:.4f} g ({rv['input_rms_error_pct']:+.3f} %)"],
                  ["Welch vs target (mean / max |dB|)", f"{rv['welch_vs_target_mean_db']:+.3f} / {rv['welch_vs_target_max_abs_db']:.2f} dB"],
                  ["Response RMS: time / analytical / Welch", f"{rv['response_rms_g']:.3f} / {rv['response_rms_analytical_g']:.3f} / {rv['response_rms_welch_g']:.3f} g"],
                  ["Response 3-sigma / sample peak", f"{rv['response_3sigma_g']:.2f} / {rv['peak_abs_accel_g']:.2f} g"],
                  ["Rel. displacement RMS", f"{rv['rel_disp_rms_m']*1e6:.2f} um"], ["RMS amplification", _f(rv["amplification_rms"])],
                  ["Miles (SDOF estimate, mode at %.1f Hz)" % rv["miles_mode_hz"], _f(rv["miles_first_mode_g"])],
                  ["fs / duration / seed", f"{rv['fs_hz']:g} Hz / {rv['duration_s']:g} s / {rv['seed']}"]], [80 * mm, 95 * mm]),
          _img(g.get("graph_random_psd"), 160 * mm), _img(g.get("graph_random_time"), 160 * mm),
          Paragraph("16. FFT and PSD results", H1)]
    fft = ctx["fft"]["summary"]
    rows = [["Peak [Hz]", "Classification", "Matched modal [Hz]"]] + [
        [f"{p['frequency_hz']:.1f}", p["classification"], _f(p["matched_hz"])] for p in fft["peaks"]]
    S += [_table(rows), Paragraph(fft["note"], SMALL), _img(g.get("graph_fft"), 160 * mm)]

    # 21 pre/post
    rows = [["Pre mode", "Post mode", "Type", "Pre [Hz]", "Post [Hz]", "Shift [Hz]", "Shift [%]", "MAC"]]
    for c_ in ctx["comparison"]["modes"]:
        rows.append([c_["pre_mode"], c_["post_mode"], c_["mode_type"], f"{c_['pre_hz']:.2f}", f"{c_['post_hz']:.2f}",
                     f"{c_['shift_hz']:+.2f}", f"{c_['shift_pct']:+.3f}", f"{c_['mac']:.4f}"])
    deg = ctx["degradation"]
    S += [PageBreak(), Paragraph("17. Pre-test and post-test comparison", H1),
          Paragraph(("Hypothetical degradation applied: stiffness factor %.3g, damping ratio %.3g. " % (deg["stiffness_factor"], deg["damping_ratio"])
                     if deg["applied"] else "No degradation (healthy scenario). ") +
                    "Linear vibration simulation does not by itself predict damage; the post-test model is an explicit "
                    "configured change.", BODY), _table(rows),
          Paragraph(f"Telemetry: initial functional status {bl['functional']['status']}, final {pt['functional']['status']}.", BODY)]

    # 22-23 qualification
    rows = [["ID", "Criterion", "Result", "Limit", "Unit", "Status", "Source"]]
    for r in q["criteria"]:
        rows.append([r["criterion_id"], r["description"], _f(r["value"]), f"{r['operator']} {r['limit']}", r["unit"],
                     r["status"], r["source"]])
    S += [Paragraph("18. Qualification criteria", H1), _table(rows, [14 * mm, 52 * mm, 22 * mm, 24 * mm, 13 * mm, 22 * mm, 33 * mm]),
          Paragraph("19. Overall Simulated Qualification Assessment", H1),
          Paragraph(f"<b>{q['overall']}</b> — FAIL if any required criterion fails; INCONCLUSIVE if none fails but evidence "
                    "is missing/invalid; PASS only if every required criterion passes.", BODY),
          Paragraph(DISCLAIMER, SMALL)]

    # 24 validation, 25 conclusion, 26 assumptions, 27 references
    S += [PageBreak(), Paragraph("20. Validation results", H1),
          _table([["Check", "Value"], ["Cantilever benchmark rel. errors (modes 1-3)", ", ".join(f"{e:.2e}" for e in bm["relative_error"])],
                  ["Free vibration max rel. error", f"{fv['max_rel_error']:.2e}"],
                  ["Random input RMS error", f"{rv['input_rms_error_pct']:+.4f} %"],
                  ["Response RMS time vs analytical", f"{100*(rv['response_rms_g']-rv['response_rms_analytical_g'])/rv['response_rms_analytical_g']:+.3f} %"],
                  ["Evidence checks", ", ".join(f"{k}: {'ok' if v else 'FAILED'}" for k, v in q["evidence"].items())]], [80 * mm, 95 * mm]),
          Paragraph("Full benchmark suite: results/validation/validation_report.md (scripts/validate_project.py).", SMALL),
          Paragraph("21. Conclusion", H1), Paragraph(
              f"For campaign {campaign.code} ({campaign.scenario}) the simulated assessment is {q['overall']}. " +
              ("Failing criteria: " + ", ".join(f"{r['criterion_id']} ({r['description']})" for r in q["criteria"] if r["status"] == "FAIL") + ". "
               if q["counts"]["FAIL"] else "No required criterion failed. ") +
              "These conclusions are limited to the reduced-order model, the educational profile and synthetic telemetry.", BODY),
          Paragraph("22. Assumptions and limitations", H1)]
    for a in ["Reduced-order beam model with rigid-diaphragm composite rail section (upper-bound stiffness); not a 3D FEA.",
              "Fixed-base boundary condition; dispenser rail contact, joints and fasteners not modelled.",
              "Uniform modal damping; lateral CG offsets (bending-torsion coupling) neglected.",
              "Equivalent-static stress only; no random-vibration stress, fatigue or stress concentrations.",
              "All excitation levels and acceptance limits are educational assumptions, not launch-provider requirements.",
              "Telemetry is synthetic; detector performance on real data may differ.",
              "Degradation is an explicit hypothetical stiffness/damping change, not a damage prediction."]:
        S.append(Paragraph("• " + a, BODY))
    S += [Paragraph("23. References", H1)]
    for r in ["NASA GSFC-STD-7000 (General Environmental Verification Standard) — consulted for context only; no limits taken from it.",
              "Cal Poly, CubeSat Design Specification — context for the 3U form factor; dimensions here are educational.",
              "Typical handbook properties of aluminium 6061-T6 (density 2700 kg/m^3, E ~ 69 GPa, yield ~ 276 MPa).",
              "Rao, S. S., Mechanical Vibrations; Chopra, A. K., Dynamics of Structures — SDOF/MDOF, base excitation, modal superposition.",
              "SciPy documentation: scipy.linalg.eigh, scipy.signal.welch, scipy.integrate.solve_ivp.",
              "scikit-learn documentation: sklearn.ensemble.IsolationForest. SQLite documentation: WAL, foreign keys, backup API."]:
        S.append(Paragraph("• " + r, SMALL))
    doc.build(S, onFirstPage=_footer, onLaterPages=_footer)
    return path
