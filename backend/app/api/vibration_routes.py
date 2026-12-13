"""Member 3 vibration endpoints: free vibration, sine sweep, random vibration (+ FFT / PSD) and archived runs.

Time series are downsampled for plotting (peak-preserving); full-resolution data is in the campaign exports.
"""
from typing import Literal

import numpy as np
from flask import Blueprint, current_app
from pydantic import BaseModel, Field

from app import ApiError
from app.api import ok, parse_body
from app.config import G0, load_qualification_profile, load_satellite_config
from app.database.archive_service import load_vibration_arrays
from app.database.models import VibrationRun
from app.extensions import db
from app.services import engineering as eng
from app.structural.signal_processing import amplitude_spectrum, welch_psd
from app.utils.serialization import downsample_indices, minmax_downsample

bp = Blueprint("vibration", __name__, url_prefix="/api/vibration")
PLOT_POINTS = 3000


def _down(t, series: dict, n=PLOT_POINTS) -> dict:
    """Pick indices that keep the peaks of the first series, apply them to all series."""
    first = np.asarray(next(iter(series.values())))
    idx = minmax_downsample(first, n)
    return {"t": np.asarray(t)[idx], **{k: np.asarray(v)[idx] for k, v in series.items()}}


def _setup(stiffness_factor, damping_ratio):
    cfg_dir = current_app.config["CONFIG_DIR"]
    profile = load_qualification_profile(cfg_dir)
    try:
        bundle = eng.structural_bundle(load_satellite_config(cfg_dir), profile, stiffness_factor, damping_ratio)
    except ValueError as e:
        raise ApiError(str(e), 422) from None
    return bundle, profile


class Common(BaseModel):
    axis: Literal["X", "Y", "Z"] = "X"
    stiffness_factor: float = Field(default=1.0, ge=0.05, le=1.5)
    damping_ratio: float | None = Field(default=None, gt=0, lt=0.5)


class FreeIn(Common):
    initial_displacement_m: float = Field(default=1e-4, gt=0, le=0.01)
    initial_velocity_m_s: float = Field(default=0.0, ge=-10, le=10)
    duration_s: float = Field(default=0.25, gt=0.005, le=5)
    fs_hz: float = Field(default=10000, ge=1000, le=50000)


class SineIn(Common):
    f_start_hz: float = Field(default=20, gt=0, le=4000)
    f_end_hz: float = Field(default=2000, gt=0, le=4900)
    amplitude_g: float = Field(default=0.5, gt=0, le=20)
    sweep_type: Literal["log", "linear"] = "log"
    time_domain_duration_s: float = Field(default=4.0, ge=0.5, le=20)


class RandomIn(Common):
    psd_breakpoints_hz_g2: list[list[float]] | None = None
    interpolation: Literal["loglog", "linear"] = "loglog"
    fs_hz: float = Field(default=10000, ge=2000, le=40000)
    duration_s: float = Field(default=4.0, ge=0.5, le=20)
    seed: int = Field(default=7, ge=0, le=2 ** 31 - 1)


@bp.post("/free")
def free():
    b = parse_body(FreeIn)
    bundle, profile = _setup(b.stiffness_factor, b.damping_ratio)
    try:
        fv = eng.free_vibration(bundle, profile, b.axis, b.model_dump(include={
            "initial_displacement_m", "initial_velocity_m_s", "duration_s", "fs_hz"}))
    except ValueError as e:
        raise ApiError(str(e), 422) from None
    series = _down(fv["t"], {"x_num": fv["x_num"], "x_ana": fv["x_ana"], "v_num": fv["v_num"],
                             "a_num": fv["a_num"], "envelope": fv["envelope"]})
    f, amp = amplitude_spectrum(fv["x_num"], b.fs_hz, detrend=False)
    keep = f <= 3000
    return ok({"summary": fv["summary"], "series": series, "fft": {"f": f[keep], "amp": amp[keep]}})


@bp.post("/sine-sweep")
def sine_sweep():
    b = parse_body(SineIn)
    if b.f_start_hz >= b.f_end_hz:
        raise ApiError("f_start_hz must be smaller than f_end_hz", 422)
    bundle, profile = _setup(b.stiffness_factor, b.damping_ratio)
    over = b.model_dump(include={"axis", "f_start_hz", "f_end_hz", "amplitude_g", "sweep_type", "time_domain_duration_s"})
    if b.damping_ratio:
        over["damping_ratio"] = b.damping_ratio
    try:
        sw = eng.sine_sweep(bundle, profile, over)
    except ValueError as e:
        raise ApiError(str(e), 422) from None
    td = sw["time"]
    return ok({"summary": sw["summary"],
               "frf": {"f": sw["frequencies_hz"], "transmissibility": sw["transmissibility"],
                       "phase_deg": sw["phase_deg"], "abs_accel_g": sw["abs_accel_m_s2"] / G0,
                       "rel_disp_mm": sw["rel_disp_m"] * 1000},
               "time": _down(td["t"], {"abs_accel_g": td["absolute_acceleration_m_s2"] / G0,
                                       "base_g": td["base_m_s2"] / G0, "rel_disp_mm": td["relative_displacement_m"] * 1e3,
                                       "inst_freq_hz": td["inst_freq_hz"]}),
               "modes": [{k: m[k] for k in ("mode", "frequency_hz", "mode_type")} for m in bundle["modal"]["modes"]]})


@bp.post("/random")
def random():
    b = parse_body(RandomIn)
    bundle, profile = _setup(b.stiffness_factor, b.damping_ratio)
    over = b.model_dump(include={"axis", "interpolation", "fs_hz", "duration_s", "seed"})
    if b.psd_breakpoints_hz_g2:
        bp_ = b.psd_breakpoints_hz_g2
        if len(bp_) < 2 or any(len(p) != 2 or p[1] <= 0 for p in bp_) or any(q[0] <= p[0] for p, q in zip(bp_, bp_[1:])):
            raise ApiError("PSD breakpoints must be [Hz, g^2/Hz] pairs with increasing frequency and positive PSD", 422)
        over["psd_breakpoints_hz_g2"] = bp_
    if b.damping_ratio:
        over["damping_ratio"] = b.damping_ratio
    try:
        rv = eng.random_vibration(bundle, profile, over)
    except ValueError as e:
        raise ApiError(str(e), 422) from None
    fft = eng.fft_analysis(rv, bundle["modal"])
    p = rv["psd"]
    m = (p["f_hz"] > 0) & (p["f_hz"] <= 3000)
    fi = downsample_indices(int(np.sum(fft["f_hz"] <= 3000)), 4000)
    return ok({"summary": rv["summary"], "fft_summary": fft["summary"],
               "time": _down(rv["t"], {"abs_accel_g": rv["absolute_acceleration_m_s2"] / G0,
                                       "base_g": rv["base_m_s2"] / G0,
                                       "rel_disp_um": rv["relative_displacement_m"] * 1e6}),
               "psd": {"f": p["f_hz"][m], "target_g2": p["target_si"][m] / G0 ** 2, "input_g2": p["input_si"][m] / G0 ** 2,
                       "response_g2": p["response_si"][m] / G0 ** 2,
                       "response_analytical_g2": p["response_analytical_si"][m] / G0 ** 2},
               "fft": {"f": fft["f_hz"][fi], "response_amp_g": fft["response_amp_m_s2"][fi] / G0,
                       "input_amp_g": fft["input_amp_m_s2"][fi] / G0},
               "modes": [{k: m_[k] for k in ("mode", "frequency_hz", "mode_type")} for m_ in bundle["modal"]["modes"]]})


@bp.get("/runs")
def runs():
    from flask import request
    q = VibrationRun.query
    if request.args.get("campaign_id"):
        q = q.filter_by(campaign_id=int(request.args["campaign_id"]))
    return ok([r.to_dict() for r in q.order_by(VibrationRun.id.desc()).limit(200)])


@bp.get("/runs/<int:run_id>")
def run_detail(run_id):
    r = db.session.get(VibrationRun, run_id)
    if r is None:
        raise ApiError("Vibration run not found", 404)
    try:
        a = load_vibration_arrays(r)
    except IOError as e:
        raise ApiError(str(e), 500) from None
    out = {"run": r.to_dict(), "series": _down(a["time_s"], {"abs_accel": a["abs_accel"], "rel_disp": a["rel_disp"],
                                                            "base_accel": a["base_accel"]})}
    if "frequency_hz" not in a:  # time-domain run: add spectrum and PSD computed from the stored samples
        f, amp = amplitude_spectrum(a["abs_accel"], r.fs_hz)
        fw, pw = welch_psd(a["abs_accel"], r.fs_hz)
        k1, k2 = f <= 3000, fw <= 3000
        i1 = downsample_indices(int(k1.sum()), 4000)
        out["fft"] = {"f": f[k1][i1], "amp": amp[k1][i1]}
        out["psd"] = {"f": fw[k2], "psd_si": pw[k2]}
    else:
        out["frequency_hz"] = a["frequency_hz"]
    return ok(out)
