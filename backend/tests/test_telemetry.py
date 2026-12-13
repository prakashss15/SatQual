"""Member 1 tests: simulator, fault injection, preprocessing, detection, health, evaluation."""
import numpy as np
import pandas as pd
import pytest

from app.config import sensor_limits_for
from app.telemetry import SENSORS
from app.telemetry.anomaly_detection import detect_statistical, threshold_states
from app.telemetry.evaluation import sample_metrics
from app.telemetry.fault_injection import generate_telemetry
from app.telemetry.health_monitor import classify, functional_status
from app.telemetry.pipeline import analyse
from app.telemetry.preprocessing import preprocess
from app.telemetry.sensor_simulator import SimParams


def gen(limits_cfg, n=2000, seed=1, faults=None, scenario="ground"):
    return generate_telemetry(SimParams(n_samples=n, seed=seed, scenario=scenario),
                              sensor_limits_for(limits_cfg, scenario), faults or [])


def test_seed_reproducibility(limits_cfg):
    a, _, _ = gen(limits_cfg, seed=5)
    b, _, _ = gen(limits_cfg, seed=5)
    c, _, _ = gen(limits_cfg, seed=6)
    pd.testing.assert_frame_equal(a, b)
    assert not np.allclose(a["obc_temp"], c["obc_temp"])


def test_schema_and_physics(limits_cfg):
    raw, truth, mask = gen(limits_cfg)
    assert list(raw.columns) == ["sample_index", "timestamp", "scenario", "phase", *SENSORS]
    assert truth.empty and not mask.any()
    assert raw["timestamp"].is_monotonic_increasing
    # ground test: accelerometer reads ~ +1 g on Z; orbit reads ~0 g
    assert abs(raw["accel_z"].mean() - 9.80665) < 0.05
    orbit, _, _ = gen(limits_cfg, scenario="orbit")
    assert abs(orbit["accel_z"].mean()) < 0.05
    # SOC consistent with integrated current (coulomb counting, + = discharge)
    soc_pred = 90.0 - np.cumsum(np.r_[0, raw["battery_current"].to_numpy()[:-1]]) * 1.0 / (3600 * 5.2) * 100
    assert np.max(np.abs(np.clip(soc_pred, 0, 100) - raw["battery_soc"])) < 0.6  # current noise integrates slightly


def test_fault_injection_labels_separate(limits_cfg):
    faults = [{"fault_type": "battery_overheating", "start_index": 500, "duration_samples": 400, "severity": "critical"}]
    raw, truth, mask = gen(limits_cfg, faults=faults)
    assert len(truth) == 1 and truth.iloc[0]["sensor_id"] == "battery_temp"
    assert "truth" not in raw.columns and "label" not in raw.columns  # labels never in telemetry
    assert raw["battery_temp"].iloc[500:900].max() > limits_cfg["sensors"]["battery_temp"]["critical_max"]
    assert mask[500:900].all() and not mask[:500].any()


def test_unknown_fault_rejected(limits_cfg):
    with pytest.raises(ValueError):
        gen(limits_cfg, faults=[{"fault_type": "alien_attack", "start_index": 1, "duration_samples": 5}])


def test_missing_and_duplicates(limits_cfg):
    raw, _, _ = gen(limits_cfg, n=300)
    raw.loc[10:12, "obc_temp"] = np.nan          # short gap -> interpolated
    raw.loc[50:70, "obc_temp"] = np.nan          # long gap -> stays missing
    raw = pd.concat([raw, raw.iloc[[5]]])        # duplicate timestamp
    lim = sensor_limits_for(limits_cfg, "ground")
    pre = preprocess(raw, lim, {**limits_cfg["missing_data"], **limits_cfg["preprocessing"]})
    assert pre["rows_out"] == 300
    assert pre["clean"]["obc_temp"].iloc[10:13].notna().all()
    assert pre["clean"]["obc_temp"].iloc[50:71].isna().all()
    assert (pre["quality"]["obc_temp"].iloc[10:13] == "INTERPOLATED").all()
    assert any(x["step"] == "duplicate_detection" for x in pre["log"])
    assert raw["obc_temp"].isna().sum() == 24     # raw input not modified


def test_threshold_persistence_and_hysteresis():
    lim = {"warning_min": 0, "warning_max": 10, "critical_min": -10, "critical_max": 20}
    x = np.array([5, 11, 5, 11, 11, 11, 11, 9.9, 9.9, 9.9, 5, 5, 5], dtype=float)
    s = threshold_states(x, lim, persistence=3, hysteresis=0.02)
    assert s[1] == 0 and s[3] == 0 and s[5] == 1      # single excursions ignored; 3 consecutive -> WARNING
    assert s[8] == 1                                  # 9.9 is inside but not by the hysteresis margin (9.8)
    assert s[12] == 0                                 # cleared after 3 samples well inside


def test_statistical_uses_only_past_and_zero_variance(limits_cfg):
    lim = sensor_limits_for(limits_cfg, "ground")
    v = pd.DataFrame({s: np.full(200, 1.0) for s in SENSORS})
    v.loc[150, "obc_temp"] = 30.0
    st = detect_statistical(v, lim, {"window": 40, "min_history": 20, "z_threshold": 6})
    assert st["flags"]["obc_temp"].iloc[150]
    assert not st["flags"]["obc_temp"].iloc[:150].any()        # zero variance handled, no false flags
    assert st["insufficient"]["obc_temp"].iloc[:20].all()


def test_health_classification_rules():
    thr = {"states": pd.DataFrame({s: [0, 0, 2, 0] for s in SENSORS}),
           "stuck": pd.DataFrame({s: [False] * 4 for s in SENSORS}),
           "missing": pd.DataFrame({s: [False] * 4 for s in SENSORS})}
    thr["states"].loc[1, "obc_temp"] = 1
    thr["missing"].loc[3, "battery_voltage"] = True            # essential sensor missing
    h = classify(thr, {"unknown_if_missing_fraction_ge": 0.3, "essential_sensors": ["battery_voltage"]})
    assert list(h["overall"]) == ["NORMAL", "WARNING", "CRITICAL", "UNKNOWN"]
    assert functional_status(np.array([]))["status"] == "UNKNOWN"   # no data is never NORMAL
    assert functional_status(np.array(["NORMAL", "CRITICAL"]))["status"] == "CRITICAL"


def test_metric_correctness():
    t = np.array([1, 1, 0, 0, 1, 0], bool)
    p = np.array([1, 0, 0, 1, 1, 0], bool)
    m = sample_metrics(t, p)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 1, 1, 2)
    assert m["precision"] == pytest.approx(2 / 3) and m["recall"] == pytest.approx(2 / 3)
    assert m["false_positive_rate"] == pytest.approx(1 / 3)
    assert sample_metrics(np.zeros(3, bool), np.zeros(3, bool))["precision"] is None   # undefined, not invented


def test_pipeline_detects_faults_and_healthy_is_normal(limits_cfg):
    raw, truth, mask = gen(limits_cfg, n=3000)
    r = analyse(raw, limits_cfg, "ground", mask, truth)
    assert r["functional"]["status"] == "NORMAL"
    assert r["evaluation"]["threshold"]["per_sample"]["false_positive_rate"] == 0.0
    faults = [{"fault_type": "excessive_vibration", "start_index": 1000, "duration_samples": 200, "severity": "critical"}]
    raw, truth, mask = gen(limits_cfg, n=3000, faults=faults)
    r = analyse(raw, limits_cfg, "ground", mask, truth)
    assert r["functional"]["status"] == "CRITICAL"
    assert r["evaluation"]["threshold"]["per_event"]["detected_events"] == 1


def test_isolation_forest_trained_without_labels(limits_cfg):
    raw, truth, mask = gen(limits_cfg, n=1000)
    r = analyse(raw, limits_cfg, "ground", None, None)
    info = r["isolation_info"]
    assert info["train_samples"] > 0 and info["validation_samples"] > 0
    assert all("truth" not in f and "label" not in f for f in info["features"])
    assert r["evaluation"]["threshold"]["available"] is False   # no ground truth -> metrics unavailable
