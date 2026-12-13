"""Centralised paths, Flask settings and validated YAML configuration loading."""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PROJECT_ROOT = Path(os.getenv("SATQUAL_ROOT", Path(__file__).resolve().parents[2])).resolve()
CONFIG_DIR = PROJECT_ROOT / "configs"
DATA_DIR = PROJECT_ROOT / "data"
DATASETS_DIR = PROJECT_ROOT / "datasets"
RESULTS_DIR = PROJECT_ROOT / "results"
G0 = 9.80665  # standard gravity, m/s^2


class BaseSettings:
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    JSON_SORT_KEYS = False
    MAX_CONTENT_LENGTH = 20 * 1024 * 1024  # 20 MiB upload limit
    CORS_ORIGINS = [o.strip() for o in os.getenv(
        "SATQUAL_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
    MAX_CONCURRENT_JOBS = int(os.getenv("SATQUAL_MAX_JOBS", "1"))
    DATA_DIR = DATA_DIR
    DATASETS_DIR = DATASETS_DIR
    RESULTS_DIR = RESULTS_DIR
    CONFIG_DIR = CONFIG_DIR
    STORAGE_ROOT = PROJECT_ROOT          # every stored file path is relative to this root
    SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"timeout": 15, "check_same_thread": False}}

    def __init__(self) -> None:
        db_path = Path(os.getenv("SATQUAL_DB", DATA_DIR / "satqual.db")).resolve()
        self.DB_PATH = db_path
        self.SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path.as_posix()}"


class TestSettings(BaseSettings):
    TESTING = True

    def __init__(self, tmp: Path) -> None:
        self.DB_PATH = tmp / "test.db"
        self.SQLALCHEMY_DATABASE_URI = f"sqlite:///{self.DB_PATH.as_posix()}"
        self.DATA_DIR = tmp / "data"
        self.DATASETS_DIR = tmp / "datasets"
        self.RESULTS_DIR = tmp / "results"
        self.STORAGE_ROOT = tmp


# --------------------------------------------------------------------------------------------- validation models
class _Strict(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)


class Rail(_Strict):
    section: Literal["solid_square"]
    side_m: float = Field(gt=0.001, le=0.03)


class InternalPlates(_Strict):
    thickness_m: float = Field(gt=0.0002, le=0.02)
    z_positions_m: list[float] = Field(max_length=8)


class Geometry(_Strict):
    width_m: float = Field(gt=0.03, le=0.5)
    depth_m: float = Field(gt=0.03, le=0.5)
    height_m: float = Field(gt=0.05, le=1.5)
    rail: Rail
    end_plate_thickness_m: float = Field(gt=0.0002, le=0.02)
    internal_plates: InternalPlates

    @model_validator(mode="after")
    def _fits(self):
        if 2 * self.rail.side_m >= min(self.width_m, self.depth_m):
            raise ValueError("Rails do not fit inside the width/depth envelope")
        t = self.end_plate_thickness_m
        for z in self.internal_plates.z_positions_m:
            if not (t + self.internal_plates.thickness_m / 2 <= z <= self.height_m - t - self.internal_plates.thickness_m / 2):
                raise ValueError(f"Internal plate at z={z} m lies outside the space between end plates")
        return self


class Material(_Strict):
    name: str
    density_kg_m3: float = Field(gt=100, le=25000)
    youngs_modulus_pa: float = Field(gt=1e8, le=1e12)
    poissons_ratio: float = Field(gt=-0.99, lt=0.5)
    yield_strength_pa: float = Field(gt=1e6, le=1e10)


class Component(_Strict):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    name: str
    subsystem: str
    mass_kg: float = Field(gt=0, le=50)
    center_m: list[float] = Field(min_length=3, max_length=3)
    size_m: list[float] = Field(min_length=3, max_length=3)

    @field_validator("size_m")
    @classmethod
    def _positive(cls, v):
        if min(v) <= 0:
            raise ValueError("component sizes must be positive")
        return v


class SatelliteConfig(_Strict):
    satellite: dict[str, Any]
    geometry: Geometry
    material: Material
    damping: dict[str, float]
    components: list[Component] = Field(min_length=1, max_length=64)
    static_loads: dict[str, Any]
    modal_model: dict[str, int]

    @model_validator(mode="after")
    def _checks(self):
        z = self.damping.get("modal_damping_ratio", 0)
        if not 0 < z < 0.5:
            raise ValueError("modal_damping_ratio must lie in (0, 0.5)")
        ne = self.modal_model.get("n_elements", 0)
        if not 4 <= ne <= 200:
            raise ValueError("modal_model.n_elements must be in [4, 200]")
        ids = [c.id for c in self.components]
        if len(ids) != len(set(ids)):
            raise ValueError("component ids must be unique")
        return self


class SensorDef(_Strict):
    name: str
    unit: str
    subsystem: str
    noise_sigma: float = Field(ge=0)
    normal_min: float
    normal_max: float
    warning_min: float
    warning_max: float
    critical_min: float
    critical_max: float

    @model_validator(mode="after")
    def _nested(self):
        if not (self.critical_min < self.warning_min <= self.normal_min < self.normal_max
                <= self.warning_max < self.critical_max):
            raise ValueError(f"{self.name}: limits must satisfy critical_min < warning_min <= normal_min < "
                             "normal_max <= warning_max < critical_max")
        return self


class SensorLimits(_Strict):
    sampling_interval_s: float = Field(gt=0, le=3600)
    sensors: dict[str, SensorDef]


class QualificationProfile(_Strict):
    sine_sweep: dict[str, Any]
    random_vibration: dict[str, Any]
    criteria: list[dict[str, Any]]

    @model_validator(mode="after")
    def _psd(self):
        bp = self.random_vibration["psd_breakpoints_hz_g2"]
        f = [p[0] for p in bp]
        fs = self.random_vibration["fs_hz"]
        if len(bp) < 2 or any(b <= a for a, b in zip(f, f[1:])) or any(p[1] <= 0 for p in bp):
            raise ValueError("PSD breakpoints must have increasing frequency and positive PSD")
        if f[-1] >= fs / 2:
            raise ValueError("Highest PSD breakpoint must be below the Nyquist frequency")
        s = self.sine_sweep
        if not 0 < s["f_start_hz"] < s["f_end_hz"] < s["fs_hz"] / 2:
            raise ValueError("Sine sweep must satisfy 0 < f_start < f_end < fs/2")
        return self


# --------------------------------------------------------------------------------------------- loading helpers
def _read_yaml(name: str, config_dir: Path | None = None) -> dict:
    path = (config_dir or CONFIG_DIR) / name
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def validate_satellite(cfg: dict) -> dict:
    return SatelliteConfig.model_validate(cfg).model_dump()


def validate_sensor_limits(cfg: dict) -> dict:
    cfg = {**cfg, **SensorLimits.model_validate(cfg).model_dump()}
    for key, s in cfg["sensors"].items():
        for scen, ov in (s.get("scenario_overrides") or {}).items():
            merged = {**s, **ov}
            merged.pop("scenario_overrides", None)
            SensorDef.model_validate(merged)
    return cfg


def validate_profile(cfg: dict) -> dict:
    QualificationProfile.model_validate(cfg)
    return cfg


def load_satellite_config(config_dir: Path | None = None) -> dict:
    return validate_satellite(_read_yaml("satellite.yaml", config_dir))


def load_sensor_limits(config_dir: Path | None = None) -> dict:
    return validate_sensor_limits(_read_yaml("sensor_limits.yaml", config_dir))


def load_qualification_profile(config_dir: Path | None = None) -> dict:
    return validate_profile(_read_yaml("qualification_profile.yaml", config_dir))


def sensor_limits_for(limits_cfg: dict, scenario: str) -> dict[str, dict]:
    """Return per-sensor limits with scenario overrides (e.g. accelerometer in orbit) applied."""
    out = {}
    for key, s in limits_cfg["sensors"].items():
        merged = {k: v for k, v in s.items() if k != "scenario_overrides"}
        merged.update((s.get("scenario_overrides") or {}).get(scenario, {}))
        out[key] = merged
    return out


def deep_merge(base: dict, override: dict | None) -> dict:
    """Return a copy of ``base`` updated recursively with ``override`` (lists are replaced)."""
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out
