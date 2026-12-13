"""Engineering graphs (PNG) rendered with matplotlib's non-interactive Agg backend from computed data only."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from app.config import G0  # noqa: E402
from app.utils.serialization import downsample_indices, minmax_downsample  # noqa: E402

plt.rcParams.update({"figure.dpi": 110, "font.size": 8.5, "axes.grid": True, "grid.alpha": 0.3,
                     "axes.spines.top": False, "axes.spines.right": False})
C = {"blue": "#1f5fbf", "cyan": "#0e9fb5", "orange": "#d9822b", "red": "#c23b3b", "grey": "#6b7280",
     "green": "#2e8b57", "purple": "#7c4dbd"}


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def telemetry_overview(meta, valid, limits, health_overall, title, path: Path, events=None):
    sensors = ["battery_temp", "obc_temp", "battery_voltage", "battery_current", "battery_soc", "accel_x"]
    t = (meta["timestamp"] - meta["timestamp"].iloc[0]).dt.total_seconds().to_numpy() / 60
    idx = downsample_indices(len(t), 3000)
    fig, axes = plt.subplots(len(sensors) + 1, 1, figsize=(7.5, 9.5), sharex=True)
    for ax, s in zip(axes, sensors):
        lim = limits[s]
        ax.plot(t[idx], valid[s].to_numpy()[idx], lw=0.6, color=C["blue"])
        for k, c in (("warning", C["orange"]), ("critical", C["red"])):
            ax.axhline(lim[f"{k}_min"], color=c, lw=0.7, ls="--")
            ax.axhline(lim[f"{k}_max"], color=c, lw=0.7, ls="--")
        lo = np.nanmin(valid[s]) if valid[s].notna().any() else lim["warning_min"]
        hi = np.nanmax(valid[s]) if valid[s].notna().any() else lim["warning_max"]
        pad = 0.15 * (hi - lo + 1e-9)
        ax.set_ylim(min(lo, lim["warning_min"]) - pad, max(hi, lim["warning_max"]) + pad)
        ax.set_ylabel(f"{s}\n[{lim['unit']}]", fontsize=7)
        if events:
            for e in events:
                if e["sensor_id"] == s and e["method"] == "threshold" and e["severity"] in ("WARNING", "CRITICAL"):
                    ax.axvspan(t[e["start_index"]], t[min(e["end_index"], len(t) - 1)],
                               color=C["red"] if e["severity"] == "CRITICAL" else C["orange"], alpha=0.15, lw=0)
    code = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2, "UNKNOWN": -1}
    h = np.array([code[s] for s in health_overall])
    axes[-1].step(t, h, where="post", color=C["purple"], lw=0.8)
    axes[-1].set_yticks([-1, 0, 1, 2], ["UNK", "NORM", "WARN", "CRIT"])
    axes[-1].set_xlabel("Time from phase start [min]")
    axes[0].set_title(title + "  (dashed: warning / critical limits; shading: threshold events)")
    return _save(fig, path)


def anomaly_timeline(events, n_samples, dt, path: Path, title="Anomaly timeline"):
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    labels = []
    colors = {"threshold": C["red"], "statistical": C["orange"], "isolation_forest": C["purple"]}
    rows = sorted({(e["method"], e["sensor_id"] or "multichannel") for e in events})
    for i, key in enumerate(rows):
        labels.append(f"{key[0][:9]}:{key[1]}")
        for e in events:
            if (e["method"], e["sensor_id"] or "multichannel") == key:
                ax.broken_barh([(e["start_index"] * dt / 60, max(e["duration_s"] / 60, 0.2))], (i - 0.35, 0.7),
                               color=colors[e["method"]], alpha=0.9 if e["severity"] == "CRITICAL" else 0.55)
    ax.set_yticks(range(len(labels)), labels, fontsize=6.5)
    ax.set_xlim(0, n_samples * dt / 60)
    ax.set_xlabel("Time [min]")
    ax.set_title(title + " (red threshold, orange statistical, purple Isolation Forest)")
    return _save(fig, path)


def algorithm_comparison(evaluation: dict, path: Path):
    methods = [m for m, v in evaluation.items() if v.get("available")]
    metrics = ["precision", "recall", "f1", "false_positive_rate"]
    fig, ax = plt.subplots(figsize=(7.5, 3))
    w = 0.8 / max(1, len(metrics))
    for j, k in enumerate(metrics):
        vals = [evaluation[m]["per_sample"][k] for m in methods]
        xs = np.arange(len(methods)) + j * w
        ax.bar(xs, [0 if v is None else v for v in vals], w, label=k)
        for x, v in zip(xs, vals):
            ax.text(x, (v or 0) + 0.02, "n/a" if v is None else f"{v:.2f}", ha="center", fontsize=6)
    ax.set_xticks(np.arange(len(methods)) + w * (len(metrics) - 1) / 2, methods)
    ax.set_ylim(0, 1.15)
    ax.legend(fontsize=7, ncol=4)
    ax.set_title("Per-sample detection metrics vs synthetic ground truth")
    return _save(fig, path)


def mass_budget(budget, path: Path):
    agg = {}
    for b in budget:
        key = "Structure (rails + plates)" if b["structural"] else b["name"]
        agg[key] = agg.get(key, 0) + b["mass_kg"]
    items = sorted(agg.items(), key=lambda kv: kv[1])
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    ax.barh([k for k, _ in items], [v for _, v in items], color=C["blue"])
    for i, (_, v) in enumerate(items):
        ax.text(v, i, f" {v:.3f} kg", va="center", fontsize=7)
    ax.set_xlabel("Mass [kg]")
    ax.set_title("Component mass budget")
    return _save(fig, path)


def mode_shapes(modal, path: Path, n=4):
    z = np.asarray(modal["z_m"]) * 1000
    fig, axes = plt.subplots(1, n, figsize=(7.5, 3.4), sharey=True)
    for ax, m in zip(axes, modal["modes"][:n]):
        comp = {"Bending X": "ux", "Bending Y": "uy", "Axial Z": "uz", "Torsion Z": "rz"}[m["mode_type"]]
        ax.plot(m["shape"][comp], z, "o-", ms=2, color=C["blue"])
        ax.axvline(0, color=C["grey"], lw=0.6)
        ax.set_title(f"Mode {m['mode']}: {m['frequency_hz']:.1f} Hz\n{m['mode_type']}", fontsize=7.5)
        ax.set_xlabel(f"normalised {comp}")
    axes[0].set_ylabel("Height z [mm]")
    return _save(fig, path)


def frf_compare(pre, post, path: Path):
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    ax.loglog(pre["frequencies_hz"], pre["transmissibility"], color=C["blue"], label="Pre-test")
    if post is not None:
        ax.loglog(post["frequencies_hz"], post["transmissibility"], color=C["red"], ls="--", label="Post-test")
    ax.set_xlabel("Frequency [Hz]")
    ax.set_ylabel("|a_abs / a_base|")
    ax.set_title(f"Sine-sweep acceleration transmissibility (axis {pre['axis']})")
    ax.legend()
    return _save(fig, path)


def random_psd(rv, path: Path):
    p = rv["psd"]
    f = p["f_hz"]
    m = f > 0
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    ax.loglog(f[m], p["target_si"][m] / G0 ** 2, color="k", lw=1.2, label="Target input PSD")
    ax.loglog(f[m], p["input_si"][m] / G0 ** 2, color=C["cyan"], lw=0.7, label="Input (Welch)")
    ax.loglog(f[m], p["response_si"][m] / G0 ** 2, color=C["red"], lw=0.7, label="Response (Welch)")
    ax.loglog(f[m], p["response_analytical_si"][m] / G0 ** 2, color=C["purple"], lw=0.9, ls="--",
              label="Response |T|^2 S_in (analytical)")
    s = rv["summary"]
    ax.set_xlim(10, 3000)
    ax.set_ylim(1e-5, None)
    ax.set_xlabel("Frequency [Hz]")
    ax.set_ylabel("PSD [g^2/Hz]")
    ax.set_title(f"Random vibration: input {s['input_rms_g']:.2f} grms -> response {s['response_rms_g']:.2f} grms")
    ax.legend(fontsize=7)
    return _save(fig, path)


def time_traces(t, series: dict, path: Path, title: str, max_points=4000):
    fig, axes = plt.subplots(len(series), 1, figsize=(7.5, 1.6 * len(series) + 0.6), sharex=True)
    axes = np.atleast_1d(axes)
    for ax, (label, y) in zip(axes, series.items()):
        idx = minmax_downsample(np.asarray(y), max_points)
        ax.plot(np.asarray(t)[idx], np.asarray(y)[idx], lw=0.6, color=C["blue"])
        ax.set_ylabel(label, fontsize=7)
    axes[-1].set_xlabel("Time [s]")
    axes[0].set_title(title)
    return _save(fig, path)


def free_vibration_plot(fv, path: Path):
    t = fv["t"]
    fig, ax = plt.subplots(figsize=(7.5, 3))
    ax.plot(t * 1000, fv["x_num"] * 1e6, color=C["blue"], lw=0.8, label="Numerical (DOP853)")
    ax.plot(t * 1000, fv["x_ana"] * 1e6, color=C["orange"], lw=0.8, ls="--", label="Analytical")
    ax.plot(t * 1000, fv["envelope"] * 1e6, color=C["grey"], lw=0.6)
    ax.plot(t * 1000, -fv["envelope"] * 1e6, color=C["grey"], lw=0.6, label="Decay envelope")
    s = fv["summary"]
    ax.set_title(f"SDOF free vibration: f_d = {s['fd_hz']:.1f} Hz, zeta = {s['zeta']:.3f}, "
                 f"max |error| = {s['max_abs_error_m']:.2e} m")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel("Displacement [um]")
    ax.set_xlim(0, min(t[-1] * 1000, 60))
    ax.legend(fontsize=7)
    return _save(fig, path)


def fft_plot(fft, path: Path):
    f = fft["f_hz"]
    fig, ax = plt.subplots(figsize=(7.5, 3))
    idx = minmax_downsample(fft["response_amp_m_s2"], 6000)
    ax.semilogy(f[idx], fft["response_amp_m_s2"][idx] / G0, lw=0.5, color=C["blue"], label="Response amplitude")
    for p in fft["summary"]["peaks"]:
        c = C["red"] if p["classification"] == "structural resonance" else C["grey"]
        ax.axvline(p["frequency_hz"], color=c, lw=0.8, ls="--")
    ax.set_xlim(0, 2500)
    ax.set_xlabel("Frequency [Hz]")
    ax.set_ylabel("Amplitude [g]")
    ax.set_title("FFT of random-vibration response (red dashed: peaks matched to modal frequencies)")
    return _save(fig, path)
