"""Deterministic, physically consistent health-telemetry simulator (synthetic data).

Scenarios
  * ground : laboratory functional test, 22 degC ambient, solar-simulator lamp cycling 30 min on / 15 min off,
             accelerometer at rest with +Z up -> specific force +1 g on Z.
  * orbit  : 93-min LEO-like orbit, 36 % eclipse; free fall -> accelerometer specific force ~ 0 g.
Electrical model (positive battery current = discharge):
  I_charge = eta * P_solar / V_batt;  I_batt = I_load - I_charge (taper at full charge)
  SOC_{k+1} = SOC_k - 100 * I_k * dt / (3600 * C_Ah)
  V_batt = OCV(SOC) - I_batt * R_int,   OCV = 6.4 + 1.8 * SOC/100   (2S Li-ion, simplified)
Thermal model: first-order lag  T_{k+1} = T_k + (T_eq - T_k) dt / tau  per node.
Physical faults (excessive current, abnormal discharge, overheating, undervoltage) are applied to the TRUE state
before integration so SOC / voltage / temperature respond consistently; sensor faults (drift, spikes, stuck,
missing) are applied afterwards to the MEASURED values (see fault_injection.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.config import G0
from app.telemetry import SENSORS

EPOCH = pd.Timestamp("2026-01-01T00:00:00Z")


@dataclass
class SimParams:
    n_samples: int = 10000
    dt_s: float = 1.0
    seed: int = 42
    scenario: str = "ground"            # ground | orbit
    start_time: pd.Timestamp = EPOCH
    phase: str = "baseline"
    capacity_ah: float = 5.2
    r_internal_ohm: float = 0.12
    initial: dict = field(default_factory=dict)   # e.g. {"battery_soc": 85, "battery_temp": 20}

    def validate(self):
        if not 10 <= self.n_samples <= 200_000:
            raise ValueError("n_samples must be within 10 .. 200,000")
        if not 0.1 <= self.dt_s <= 60:
            raise ValueError("sampling interval must be within 0.1 .. 60 s")
        if self.scenario not in ("ground", "orbit"):
            raise ValueError("scenario must be 'ground' or 'orbit'")
        if not 0 <= self.seed < 2 ** 32:
            raise ValueError("seed must be a non-negative 32-bit integer")
        soc = self.initial.get("battery_soc", 90.0)
        if not 0 <= soc <= 100:
            raise ValueError("initial battery_soc must be within 0..100 %")


def _smooth_step(x, width):
    return 0.5 * (1 + np.tanh(x / width))


def illumination(t: np.ndarray, scenario: str) -> np.ndarray:
    if scenario == "orbit":
        period, eclipse = 5580.0, 0.36
        ph = np.mod(t, period) / period
        # sunlit for ph < 1-eclipse, with ~15 s penumbra smoothing
        edge = 15.0 / period
        return _smooth_step(ph - 0.0, edge) * _smooth_step((1 - eclipse) - ph, edge)
    period, on = 2700.0, 1800.0
    tt = np.mod(t, period)
    return _smooth_step(tt - 5.0, 5.0) * _smooth_step(on - tt, 5.0)


def simulate(params: SimParams, limits: dict, physical_faults: list[dict] | None = None,
             rng: np.random.Generator | None = None) -> pd.DataFrame:
    """Return the TRUE (noise-free) physical state plus deterministic noise-free columns per sensor."""
    params.validate()
    n, dt = params.n_samples, params.dt_s
    rng = rng or np.random.default_rng(params.seed)
    t = np.arange(n) * dt
    sun = illumination(t, params.scenario)
    spin = 1 - 0.12 * np.cos(2 * np.pi * t / 420.0) if params.scenario == "orbit" else np.ones(n)
    solar_v = 8.6 * sun + 0.02 * sun * np.sin(2 * np.pi * t / 600)
    solar_i = 0.90 * sun * spin

    payload_on = (np.mod(t, 5580 if params.scenario == "orbit" else 2700) < 600).astype(float)
    comms_on = (np.mod(t + 300, 1800) < 120).astype(float)
    load = 0.45 + 0.30 * payload_on + 0.40 * comms_on

    extra_load = np.zeros(n)
    heat_batt, heat_obc = np.zeros(n), np.zeros(n)
    v_drop = np.zeros(n)
    for f in physical_faults or []:
        a, b = f["start_index"], f["end_index"]
        prof = f["profile"]
        if f["fault_type"] in ("excessive_current", "abnormal_discharge"):
            extra_load[a:b] += prof
        elif f["fault_type"] == "battery_overheating":
            heat_batt[a:b] += prof
        elif f["fault_type"] == "obc_overheating":
            heat_obc[a:b] += prof
        elif f["fault_type"] == "battery_undervoltage":
            v_drop[a:b] += prof
    load = load + extra_load

    C = params.capacity_ah
    R = params.r_internal_ohm
    amb = 22.0 if params.scenario == "ground" else 8.0
    soc = np.empty(n)
    vb = np.empty(n)
    ib = np.empty(n)
    tb, to, tp = np.empty(n), np.empty(n), np.empty(n)
    soc[0] = params.initial.get("battery_soc", 90.0)
    tb[0] = params.initial.get("battery_temp", amb + 1.0)
    to[0] = params.initial.get("obc_temp", amb + 6.0)
    tp[0] = params.initial.get("payload_temp", amb + 2.0)
    # Thermal equilibrium offsets (K) and time constants (s)
    tau_b, tau_o, tau_p = 1500.0, 600.0, 900.0
    env_gain = 0.0 if params.scenario == "ground" else 14.0
    for k in range(n):
        ocv = 6.4 + 1.8 * soc[k] / 100
        v_guess = max(ocv - R * load[k], 5.0)
        i_ch = 0.90 * solar_v[k] * solar_i[k] / v_guess
        if soc[k] >= 99.9:
            i_ch = min(i_ch, load[k])                 # charge regulator taper at full charge
        ib[k] = load[k] - i_ch
        vb[k] = ocv - ib[k] * R - v_drop[k]
        if k + 1 < n:
            soc[k + 1] = np.clip(soc[k] - 100 * ib[k] * dt / (3600 * C), 0, 100)
            p_batt = ib[k] ** 2 * R
            teq_b = amb + 1.0 + env_gain * 0.35 * sun[k] + 12.0 * p_batt + heat_batt[k]
            teq_o = amb + 6.0 + env_gain * 0.6 * sun[k] + 3.0 * comms_on[k] + heat_obc[k]
            teq_p = amb + 2.0 + env_gain * 1.0 * sun[k] + 6.0 * payload_on[k]
            tb[k + 1] = tb[k] + (teq_b - tb[k]) * dt / tau_b
            to[k + 1] = to[k] + (teq_o - to[k]) * dt / tau_o
            tp[k + 1] = tp[k] + (teq_p - tp[k]) * dt / tau_p

    g_z = G0 if params.scenario == "ground" else 0.0
    df = pd.DataFrame({
        "sample_index": np.arange(n),
        "timestamp": params.start_time + pd.to_timedelta(t, unit="s"),
        "obc_temp": to, "battery_temp": tb, "payload_temp": tp,
        "battery_voltage": vb, "battery_current": ib, "battery_soc": soc,
        "solar_voltage": solar_v, "solar_current": solar_i,
        "accel_x": np.full(n, 0.02 if params.scenario == "ground" else 0.0),   # small mounting tilt on bench
        "accel_y": np.full(n, -0.015 if params.scenario == "ground" else 0.0),
        "accel_z": np.full(n, g_z),
    })
    df["scenario"] = params.scenario
    df["phase"] = params.phase
    df["illumination"] = sun
    df["load_current"] = load
    return df


def add_measurement_noise(df: pd.DataFrame, limits: dict, rng: np.random.Generator, drift_per_hour: float = 0.02):
    """Gaussian sensor noise plus a slow natural bias drift on temperature sensors."""
    out = df.copy()
    n = len(out)
    hours = (out["timestamp"] - out["timestamp"].iloc[0]).dt.total_seconds().to_numpy() / 3600
    for s in SENSORS:
        sigma = float(limits[s]["noise_sigma"])
        if sigma > 0:
            out[s] = out[s] + rng.normal(0, sigma, n)
        if s.endswith("_temp"):
            out[s] = out[s] + drift_per_hour * hours
    return out
