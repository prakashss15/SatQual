"""Three anomaly detectors. Ground-truth labels are never inputs to any detector.

1. Engineering thresholds (valid RAW values): warning / critical bands, persistence (N consecutive samples to raise
   or lower a state) and hysteresis (must re-enter the band shrunk by h * band width to clear). Also flags stuck
   sensors (identical readings on a noisy channel) and missing data.
2. Robust rolling statistics using ONLY PRECEDING samples:
       med_k = median(x_{k-W..k-1}),  MAD_k = median(|x_j - med_j|) over the same window,
       z_k = |x_k - med_k| / max(1.4826 MAD_k, sigma_floor)
   sigma_floor = max(sensor noise sigma, 1 % of the normal band) handles zero variance; fewer than min_history
   preceding samples -> no decision.
3. Isolation Forest trained ONLY on a separately generated healthy reference run (different seed), split
   chronologically into train / validation. The score threshold is the validation_quantile of held-out normal
   scores (target false-alarm rate on normal data). Features: standardised values and first differences.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from app.telemetry import SENSORS


# ---------------------------------------------------------------------------------------------- 1. thresholds
def _level(v, lim, shrink=0.0):
    wspan = lim["warning_max"] - lim["warning_min"]
    cspan = lim["critical_max"] - lim["critical_min"]
    h_w, h_c = shrink * wspan, shrink * cspan
    if v < lim["critical_min"] + h_c or v > lim["critical_max"] - h_c:
        return 2
    if v < lim["warning_min"] + h_w or v > lim["warning_max"] - h_w:
        return 1
    return 0


def threshold_states(x: np.ndarray, lim: dict, persistence: int, hysteresis: float):
    n = len(x)
    out = np.zeros(n, dtype=np.int8)
    s, up, down, run_min = 0, 0, 0, 0
    for k in range(n):
        v = x[k]
        if np.isnan(v):
            out[k] = s
            continue
        raw = _level(v, lim)
        if raw > s:
            # escalate only after `persistence` consecutive excursions; adopt the lowest level seen in the run
            up += 1
            run_min = raw if up == 1 else min(run_min, raw)
            if up >= persistence:
                s, up, down = run_min, 0, 0
        else:
            up = 0
            lc = _level(v, lim, hysteresis)
            if lc < s:
                down += 1
                if down >= persistence:
                    s, down = lc, 0
            else:
                down = 0
        out[k] = s
    return out


def stuck_flags(x: np.ndarray, window: int) -> np.ndarray:
    s = pd.Series(x)
    same = s.diff().abs().lt(1e-12)
    run = same.groupby((~same).cumsum()).cumsum()
    return (run >= window - 1).to_numpy()


def detect_threshold(valid: pd.DataFrame, limits: dict, cfg: dict) -> dict:
    per = int(cfg.get("persistence_samples", 3))
    hyst = float(cfg.get("hysteresis_fraction", 0.02))
    sw = int(cfg.get("stuck_window_samples", 20))
    states, stuck, missing = {}, {}, {}
    for s in SENSORS:
        x = valid[s].to_numpy(dtype=float)
        states[s] = threshold_states(x, limits[s], per, hyst)
        stuck[s] = stuck_flags(x, sw) if limits[s]["noise_sigma"] > 0 else np.zeros(len(x), dtype=bool)
        missing[s] = np.isnan(x)
    return {"states": pd.DataFrame(states), "stuck": pd.DataFrame(stuck), "missing": pd.DataFrame(missing)}


# ---------------------------------------------------------------------------------------------- 2. statistics
def detect_statistical(valid: pd.DataFrame, limits: dict, cfg: dict) -> dict:
    W = int(cfg.get("window", 120))
    mh = int(cfg.get("min_history", 30))
    thr = float(cfg.get("z_threshold", 6.0))
    z_all, flag_all, insuff = {}, {}, {}
    for s in SENSORS:
        x = valid[s]
        prev = x.shift(1)
        med = prev.rolling(W, min_periods=mh).median()
        dev = (prev - med.shift(0)).abs()       # deviation of each preceding sample from its window median
        mad = dev.rolling(W, min_periods=mh).median()
        lim = limits[s]
        floor = max(lim["noise_sigma"], 0.01 * (lim["normal_max"] - lim["normal_min"]))
        scale = np.maximum(1.4826 * mad.to_numpy(), floor)
        z = (x - med).abs().to_numpy() / scale
        z_all[s] = z
        insuff[s] = med.isna().to_numpy()
        flag_all[s] = np.nan_to_num(z, nan=0.0) > thr
    return {"z": pd.DataFrame(z_all), "flags": pd.DataFrame(flag_all), "insufficient": pd.DataFrame(insuff),
            "threshold": thr}


# ---------------------------------------------------------------------------------------------- 3. isolation forest
# Integrated states (battery SOC) wander outside any finite training range in longer runs; only their rate of
# change is used as a feature.
LEVEL_FEATURES = [s for s in SENSORS if s != "battery_soc"]


def _features(clean: pd.DataFrame, mu: pd.Series, sd: pd.Series, med: pd.Series) -> np.ndarray:
    x = clean[SENSORS].fillna(med)
    zs = (x - mu) / sd
    d = zs.diff().fillna(0.0)
    return np.hstack([zs[LEVEL_FEATURES].to_numpy(), d.to_numpy()])


class IsolationForestDetector:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.model = None
        self.threshold = None
        self.info: dict = {}

    def fit(self, reference_clean: pd.DataFrame):
        n = len(reference_clean)
        cut = int(n * float(self.cfg.get("train_fraction", 0.7)))
        train, val = reference_clean.iloc[:cut], reference_clean.iloc[cut:]
        self.mu = train[SENSORS].mean()
        self.sd = train[SENSORS].std().replace(0, 1.0).fillna(1.0)
        self.sd = self.sd.where(self.sd > 1e-9, 1.0)
        self.med = train[SENSORS].median()
        Xtr = _features(train, self.mu, self.sd, self.med)
        Xva = _features(val, self.mu, self.sd, self.med)
        self.model = IsolationForest(n_estimators=int(self.cfg.get("n_estimators", 200)),
                                     max_samples=int(self.cfg.get("max_samples", 256)),
                                     random_state=int(self.cfg.get("seed", 1234)), n_jobs=1).fit(Xtr)
        sv = self.model.score_samples(Xva)
        q = float(self.cfg.get("validation_quantile", 0.995))
        self.threshold = float(np.quantile(sv, 1 - q))
        self.info = {"train_samples": int(len(train)), "validation_samples": int(len(val)),
                     "score_threshold": self.threshold, "validation_false_alarm_rate": float(np.mean(sv < self.threshold)),
                     "features": [f"{s}_z" for s in LEVEL_FEATURES] + [f"{s}_dz" for s in SENSORS],
                     "training_data": "Separately generated healthy reference run (no faults, different seed)"}
        return self

    def predict(self, clean: pd.DataFrame) -> dict:
        X = _features(clean, self.mu, self.sd, self.med)
        score = self.model.score_samples(X)
        return {"score": score, "flags": score < self.threshold, "threshold": self.threshold}


# ---------------------------------------------------------------------------------------------- events
def runs(mask: np.ndarray, merge_gap: int = 0):
    m = np.asarray(mask, dtype=bool)
    edges = np.diff(np.r_[0, m.astype(np.int8), 0])
    spans = list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))
    if merge_gap <= 0 or not spans:
        return spans
    merged = [list(spans[0])]
    for a, b in spans[1:]:
        if a - merged[-1][1] <= merge_gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [tuple(s) for s in merged]


def build_events(meta: pd.DataFrame, valid: pd.DataFrame, limits: dict, thr: dict, stat: dict, iso: dict | None,
                 dt: float, merge_gap: int, persistence: int) -> list[dict]:
    ts = meta["timestamp"].reset_index(drop=True)
    events = []

    def add(method, sensor, severity, a, b, observed, expected, score, explanation, detect_idx=None):
        events.append({"method": method, "sensor_id": sensor, "severity": severity,
                       "start_index": int(a), "end_index": int(b - 1), "detection_index": int(detect_idx if detect_idx is not None else a),
                       "start_ts": ts.iloc[a], "end_ts": ts.iloc[b - 1], "duration_s": float((b - a) * dt),
                       "observed_value": None if observed is None or not np.isfinite(observed) else float(observed),
                       "expected_range": expected, "score": None if score is None else float(score),
                       "explanation": explanation})

    for s in SENSORS:
        lim = limits[s]
        unit = lim["unit"]
        st = thr["states"][s].to_numpy()
        x = valid[s].to_numpy(dtype=float)
        for level, name in ((2, "CRITICAL"), (1, "WARNING")):
            mask = st == level if level == 1 else st >= 2
            for a, b in runs(mask):
                # back-date start to the first excursion sample that triggered the persistence counter
                a0 = max(0, a - persistence + 1)
                seg = x[a0:b]
                centre = (lim["normal_min"] + lim["normal_max"]) / 2
                obs = seg[np.nanargmax(np.abs(seg - centre))] if np.any(np.isfinite(seg)) else None
                rng = f"[{lim['warning_min']:g}, {lim['warning_max']:g}] {unit}" if level == 1 else \
                    f"[{lim['critical_min']:g}, {lim['critical_max']:g}] {unit}"
                add("threshold", s, name, a0, b, obs, rng, None,
                    f"{lim['name']} outside {'warning' if level == 1 else 'critical'} limits {rng} for "
                    f"{b - a0} samples (persistence {persistence})", detect_idx=a)
        for a, b in runs(thr["stuck"][s].to_numpy(), merge_gap):
            add("threshold", s, "WARNING", a, b, x[a], "varying signal (noise sigma "
                f"{lim['noise_sigma']:g} {unit})", None, f"{lim['name']} reading constant for {b - a} samples: stuck sensor")
        for a, b in runs(thr["missing"][s].to_numpy(), merge_gap):
            add("threshold", s, "WARNING", a, b, None, "valid numeric reading", None,
                f"{lim['name']} missing/invalid for {b - a} samples (data quality)")
        z = stat["z"][s].to_numpy()
        for a, b in runs(stat["flags"][s].to_numpy(), merge_gap):
            seg = np.nan_to_num(z[a:b])
            k = a + int(np.argmax(seg))
            add("statistical", s, "WARNING", a, b, x[k], f"robust |z| <= {stat['threshold']:g}", float(seg.max()),
                f"{lim['name']} deviates from preceding-window median (max robust z = {seg.max():.1f})")
    if iso is not None:
        sc = iso["score"]
        for a, b in runs(iso["flags"], merge_gap):
            k = a + int(np.argmin(sc[a:b]))
            add("isolation_forest", None, "WARNING", a, b, None, f"score >= {iso['threshold']:.4f}", float(sc[k]),
                f"Multichannel pattern isolated by Isolation Forest (min score {sc[k]:.4f})")
    return events
