"""Normalised relational schema for the SatQual archive.

All timestamps are stored as naive UTC DateTime and serialised as ISO-8601 with a trailing 'Z'.
JSON payloads (configuration snapshots, summaries) are stored as TEXT-backed JSON.
"""
from __future__ import annotations

from sqlalchemy import CheckConstraint, Index, UniqueConstraint
from sqlalchemy.types import JSON

from app.extensions import db
from app.utils.serialization import iso_utc, utcnow

CAMPAIGN_STATES = ("PENDING", "RUNNING", "COMPLETED", "FAILED", "INTERRUPTED")
PHASES = ("baseline", "post_test", "standalone", "reference", "uploaded")
SEVERITIES = ("WARNING", "CRITICAL")
METHODS = ("threshold", "statistical", "isolation_forest")
EVAL_METHODS = ("threshold", "statistical", "isolation_forest", "combined_any")
QUAL_STATUS = ("PASS", "FAIL", "INCONCLUSIVE")
RUN_TYPES = ("free", "sine_sweep", "random")


def _in(col, values):
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class Satellite(db.Model):
    __tablename__ = "satellites"
    id = db.Column(db.String(32), primary_key=True)                 # e.g. SAT-001
    name = db.Column(db.String(80), nullable=False)
    sat_type = db.Column(db.String(80), nullable=False)
    target_mass_kg = db.Column(db.Float, nullable=False)
    config = db.Column(JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    campaigns = db.relationship("Campaign", back_populates="satellite", passive_deletes=True)
    __table_args__ = (CheckConstraint("target_mass_kg > 0", name="target_mass_positive"),)

    def to_dict(self, full=False):
        d = {"id": self.id, "name": self.name, "type": self.sat_type, "target_mass_kg": self.target_mass_kg,
             "created_at": iso_utc(self.created_at), "updated_at": iso_utc(self.updated_at)}
        if full:
            d["config"] = self.config
        return d


class Campaign(db.Model):
    __tablename__ = "campaigns"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), nullable=False, unique=True)
    satellite_id = db.Column(db.String(32), db.ForeignKey("satellites.id", ondelete="RESTRICT"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.String(20), nullable=False, default="qualification")   # qualification | telemetry | structural
    scenario = db.Column(db.String(20), nullable=False, default="healthy")    # healthy | degraded | custom
    telemetry_scenario = db.Column(db.String(10), nullable=False, default="ground")
    data_source = db.Column(db.String(12), nullable=False, default="synthetic")
    seed = db.Column(db.Integer, nullable=False, default=42)
    status = db.Column(db.String(12), nullable=False, default="PENDING")
    current_stage = db.Column(db.String(80))
    stage_index = db.Column(db.Integer, nullable=False, default=0)
    stage_total = db.Column(db.Integer, nullable=False, default=27)
    progress_pct = db.Column(db.Float, nullable=False, default=0.0)
    error_message = db.Column(db.Text)
    options = db.Column(JSON, nullable=False, default=dict)
    satellite_snapshot = db.Column(JSON)
    sensor_limits_snapshot = db.Column(JSON)
    qualification_snapshot = db.Column(JSON)
    summary = db.Column(JSON)
    qualification_status = db.Column(db.String(12))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    started_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)
    satellite = db.relationship("Satellite", back_populates="campaigns")
    stages = db.relationship("CampaignStage", back_populates="campaign", cascade="all, delete-orphan",
                             passive_deletes=True, order_by="CampaignStage.stage_index")
    __table_args__ = (
        CheckConstraint(_in("status", CAMPAIGN_STATES), name="status_valid"),
        CheckConstraint(_in("data_source", ("synthetic", "uploaded")), name="data_source_valid"),
        CheckConstraint(_in("telemetry_scenario", ("ground", "orbit")), name="telemetry_scenario_valid"),
        CheckConstraint("progress_pct >= 0 AND progress_pct <= 100", name="progress_range"),
        CheckConstraint("qualification_status IS NULL OR " + _in("qualification_status", QUAL_STATUS), name="qual_valid"),
        Index("ix_campaigns_satellite_created", "satellite_id", "created_at"),
    )

    def to_dict(self, full=False):
        d = {"id": self.id, "code": self.code, "satellite_id": self.satellite_id, "name": self.name,
             "kind": self.kind, "scenario": self.scenario, "telemetry_scenario": self.telemetry_scenario,
             "data_source": self.data_source, "seed": self.seed, "status": self.status,
             "current_stage": self.current_stage, "stage_index": self.stage_index, "stage_total": self.stage_total,
             "progress_pct": self.progress_pct, "error_message": self.error_message,
             "qualification_status": self.qualification_status, "options": self.options,
             "created_at": iso_utc(self.created_at), "started_at": iso_utc(self.started_at),
             "finished_at": iso_utc(self.finished_at)}
        if full:
            d.update(summary=self.summary, satellite_snapshot=self.satellite_snapshot,
                     sensor_limits_snapshot=self.sensor_limits_snapshot,
                     qualification_snapshot=self.qualification_snapshot)
        return d


class CampaignStage(db.Model):
    __tablename__ = "campaign_stages"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    stage_index = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(80), nullable=False)
    status = db.Column(db.String(12), nullable=False, default="PENDING")
    started_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)
    duration_s = db.Column(db.Float)
    message = db.Column(db.Text)
    campaign = db.relationship("Campaign", back_populates="stages")
    __table_args__ = (
        UniqueConstraint("campaign_id", "stage_index", name="uq_stage_campaign_index"),
        CheckConstraint(_in("status", ("PENDING", "RUNNING", "COMPLETED", "FAILED", "SKIPPED")), name="stage_status_valid"),
    )

    def to_dict(self):
        return {"stage_index": self.stage_index, "name": self.name, "status": self.status,
                "started_at": iso_utc(self.started_at), "finished_at": iso_utc(self.finished_at),
                "duration_s": self.duration_s, "message": self.message}


class SensorDefinition(db.Model):
    __tablename__ = "sensor_definitions"
    id = db.Column(db.String(32), primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    unit = db.Column(db.String(16), nullable=False)
    subsystem = db.Column(db.String(16), nullable=False)
    noise_sigma = db.Column(db.Float, nullable=False)
    normal_min = db.Column(db.Float, nullable=False)
    normal_max = db.Column(db.Float, nullable=False)
    warning_min = db.Column(db.Float, nullable=False)
    warning_max = db.Column(db.Float, nullable=False)
    critical_min = db.Column(db.Float, nullable=False)
    critical_max = db.Column(db.Float, nullable=False)
    __table_args__ = (
        CheckConstraint("critical_min < warning_min AND warning_min <= normal_min AND normal_min < normal_max "
                        "AND normal_max <= warning_max AND warning_max < critical_max", name="limits_nested"),
        CheckConstraint("noise_sigma >= 0", name="noise_nonneg"),
    )

    def to_dict(self):
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


class TelemetryBatch(db.Model):
    """One ingestion of telemetry (generated or uploaded). The checksum prevents duplicate ingestion."""
    __tablename__ = "telemetry_batches"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    phase = db.Column(db.String(12), nullable=False)
    source = db.Column(db.String(12), nullable=False)
    record_count = db.Column(db.Integer, nullable=False)
    sample_count = db.Column(db.Integer, nullable=False)
    checksum = db.Column(db.String(64), nullable=False)
    scenario = db.Column(db.String(10), nullable=False)
    seed = db.Column(db.Integer)
    sampling_interval_s = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("campaign_id", "checksum", name="uq_batch_campaign_checksum"),
        UniqueConstraint("campaign_id", "phase", name="uq_batch_campaign_phase"),
        CheckConstraint(_in("phase", PHASES), name="batch_phase_valid"),
        CheckConstraint(_in("source", ("synthetic", "uploaded")), name="batch_source_valid"),
        CheckConstraint("record_count >= 0 AND sample_count >= 0", name="batch_counts_nonneg"),
    )

    def to_dict(self):
        return {"id": self.id, "campaign_id": self.campaign_id, "phase": self.phase, "source": self.source,
                "record_count": self.record_count, "sample_count": self.sample_count, "checksum": self.checksum,
                "scenario": self.scenario, "seed": self.seed, "sampling_interval_s": self.sampling_interval_s,
                "created_at": iso_utc(self.created_at)}


class RawTelemetry(db.Model):
    """Immutable raw measurements, long format (one row per sample x sensor). Never overwritten."""
    __tablename__ = "raw_telemetry"
    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("telemetry_batches.id", ondelete="CASCADE"), nullable=False)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    satellite_id = db.Column(db.String(32), db.ForeignKey("satellites.id", ondelete="RESTRICT"), nullable=False)
    sensor_id = db.Column(db.String(32), db.ForeignKey("sensor_definitions.id", ondelete="RESTRICT"), nullable=False)
    phase = db.Column(db.String(12), nullable=False)
    sample_index = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False)
    value = db.Column(db.Float)                                       # NULL = missing measurement
    quality = db.Column(db.String(12), nullable=False, default="OK")  # OK | MISSING | INVALID
    scenario = db.Column(db.String(10), nullable=False)
    __table_args__ = (
        UniqueConstraint("campaign_id", "phase", "sensor_id", "sample_index", name="uq_raw_unique_sample"),
        CheckConstraint("sample_index >= 0", name="raw_index_nonneg"),
        Index("ix_raw_campaign_ts", "campaign_id", "timestamp"),
        Index("ix_raw_satellite_ts", "satellite_id", "timestamp"),
        Index("ix_raw_sensor_ts", "sensor_id", "timestamp"),
    )


class ProcessedTelemetry(db.Model):
    __tablename__ = "processed_telemetry"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("telemetry_batches.id", ondelete="CASCADE"), nullable=False)
    sensor_id = db.Column(db.String(32), db.ForeignKey("sensor_definitions.id", ondelete="RESTRICT"), nullable=False)
    phase = db.Column(db.String(12), nullable=False)
    sample_index = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False)
    value_clean = db.Column(db.Float)
    value_ma = db.Column(db.Float)
    value_median = db.Column(db.Float)
    rolling_mean = db.Column(db.Float)
    rolling_std = db.Column(db.Float)
    rolling_min = db.Column(db.Float)
    rolling_max = db.Column(db.Float)
    rolling_rms = db.Column(db.Float)
    robust_z = db.Column(db.Float)
    quality_flag = db.Column(db.String(14), nullable=False)
    threshold_state = db.Column(db.Integer, nullable=False, default=0)
    sensor_health = db.Column(db.String(10), nullable=False)
    __table_args__ = (
        UniqueConstraint("campaign_id", "phase", "sensor_id", "sample_index", name="uq_proc_unique_sample"),
        CheckConstraint("threshold_state IN (0, 1, 2)", name="proc_state_valid"),
        CheckConstraint(_in("quality_flag", ("OK", "INTERPOLATED", "MISSING", "INVALID")), name="proc_quality_valid"),
        Index("ix_proc_campaign_ts", "campaign_id", "timestamp"),
        Index("ix_proc_sensor_ts", "sensor_id", "timestamp"),
    )


class HealthSample(db.Model):
    """Overall health state per sample (aggregated across sensors)."""
    __tablename__ = "health_samples"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    phase = db.Column(db.String(12), nullable=False)
    sample_index = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False)
    state = db.Column(db.String(10), nullable=False)
    reason = db.Column(db.String(400))
    iforest_score = db.Column(db.Float)
    __table_args__ = (
        UniqueConstraint("campaign_id", "phase", "sample_index", name="uq_health_sample"),
        CheckConstraint(_in("state", ("NORMAL", "WARNING", "CRITICAL", "UNKNOWN")), name="health_state_valid"),
        Index("ix_health_campaign_ts", "campaign_id", "timestamp"),
    )


class GroundTruthFault(db.Model):
    """Synthetic labels, stored separately from telemetry and never read by detectors."""
    __tablename__ = "ground_truth_faults"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    phase = db.Column(db.String(12), nullable=False)
    fault_code = db.Column(db.String(48), nullable=False)
    fault_type = db.Column(db.String(32), nullable=False)
    sensor_id = db.Column(db.String(32), db.ForeignKey("sensor_definitions.id", ondelete="RESTRICT"), nullable=False)
    start_index = db.Column(db.Integer, nullable=False)
    end_index = db.Column(db.Integer, nullable=False)
    effect_end_index = db.Column(db.Integer, nullable=False)
    start_ts = db.Column(db.DateTime, nullable=False)
    end_ts = db.Column(db.DateTime, nullable=False)
    duration_s = db.Column(db.Float, nullable=False)
    severity = db.Column(db.String(10), nullable=False)
    label = db.Column(db.String(64), nullable=False)
    group_code = db.Column(db.String(32))
    affected_runs = db.Column(JSON, nullable=False, default=list)   # [[start, stop), ...] samples altered
    __table_args__ = (
        UniqueConstraint("campaign_id", "phase", "fault_code", name="uq_fault_code"),
        CheckConstraint("end_index >= start_index AND effect_end_index >= end_index", name="fault_window_valid"),
        CheckConstraint(_in("severity", ("warning", "critical")), name="fault_severity_valid"),
    )


class AnomalyEvent(db.Model):
    __tablename__ = "anomaly_events"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    phase = db.Column(db.String(12), nullable=False)
    sensor_id = db.Column(db.String(32), db.ForeignKey("sensor_definitions.id", ondelete="RESTRICT"))  # NULL = multichannel
    method = db.Column(db.String(20), nullable=False)
    severity = db.Column(db.String(10), nullable=False)
    start_index = db.Column(db.Integer, nullable=False)
    end_index = db.Column(db.Integer, nullable=False)
    detection_index = db.Column(db.Integer, nullable=False)
    start_ts = db.Column(db.DateTime, nullable=False)
    end_ts = db.Column(db.DateTime, nullable=False)
    duration_s = db.Column(db.Float, nullable=False)
    observed_value = db.Column(db.Float)
    expected_range = db.Column(db.String(120))
    score = db.Column(db.Float)
    explanation = db.Column(db.Text, nullable=False)
    __table_args__ = (
        CheckConstraint(_in("method", METHODS), name="anomaly_method_valid"),
        CheckConstraint(_in("severity", SEVERITIES), name="anomaly_severity_valid"),
        CheckConstraint("end_index >= start_index AND duration_s > 0", name="anomaly_window_valid"),
        Index("ix_anomaly_campaign_severity", "campaign_id", "severity"),
        Index("ix_anomaly_campaign_start", "campaign_id", "start_ts"),
    )


class AnomalyEvaluation(db.Model):
    __tablename__ = "anomaly_evaluations"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    phase = db.Column(db.String(12), nullable=False)
    method = db.Column(db.String(20), nullable=False)
    available = db.Column(db.Boolean, nullable=False)
    tp = db.Column(db.Integer)
    fp = db.Column(db.Integer)
    tn = db.Column(db.Integer)
    fn = db.Column(db.Integer)
    accuracy = db.Column(db.Float)
    precision = db.Column(db.Float)
    recall = db.Column(db.Float)
    f1 = db.Column(db.Float)
    false_positive_rate = db.Column(db.Float)
    truth_events = db.Column(db.Integer)
    detected_events = db.Column(db.Integer)
    false_positive_events = db.Column(db.Integer)
    mean_delay_s = db.Column(db.Float)
    details = db.Column(JSON)
    note = db.Column(db.Text)
    __table_args__ = (
        UniqueConstraint("campaign_id", "phase", "method", name="uq_eval_method"),
        CheckConstraint(_in("method", EVAL_METHODS), name="eval_method_valid"),
    )


class StructuralModel(db.Model):
    __tablename__ = "structural_models"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    satellite_id = db.Column(db.String(32), db.ForeignKey("satellites.id", ondelete="RESTRICT"), nullable=False)
    label = db.Column(db.String(12), nullable=False)          # pre | post
    stiffness_factor = db.Column(db.Float, nullable=False)
    damping_ratio = db.Column(db.Float, nullable=False)
    total_mass_kg = db.Column(db.Float, nullable=False)
    cg_x_m = db.Column(db.Float, nullable=False)
    cg_y_m = db.Column(db.Float, nullable=False)
    cg_z_m = db.Column(db.Float, nullable=False)
    n_elements = db.Column(db.Integer, nullable=False)
    summary = db.Column(JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("campaign_id", "label", name="uq_struct_label"),
        CheckConstraint("stiffness_factor > 0 AND stiffness_factor <= 1.5", name="stiffness_factor_range"),
        CheckConstraint("damping_ratio > 0 AND damping_ratio < 1", name="damping_range"),
        CheckConstraint("total_mass_kg > 0", name="mass_positive"),
    )


class StructuralCalculation(db.Model):
    __tablename__ = "structural_calculations"
    id = db.Column(db.Integer, primary_key=True)
    structural_model_id = db.Column(db.Integer, db.ForeignKey("structural_models.id", ondelete="CASCADE"), nullable=False)
    category = db.Column(db.String(20), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    symbol = db.Column(db.String(24), nullable=False)
    formula = db.Column(db.String(200), nullable=False)
    substitution = db.Column(db.Text, nullable=False)
    value = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(16), nullable=False)
    assumption = db.Column(db.Text)
    __table_args__ = (Index("ix_calc_model_category", "structural_model_id", "category"),)


class ModalResult(db.Model):
    __tablename__ = "modal_results"
    id = db.Column(db.Integer, primary_key=True)
    structural_model_id = db.Column(db.Integer, db.ForeignKey("structural_models.id", ondelete="CASCADE"), nullable=False)
    mode_number = db.Column(db.Integer, nullable=False)
    frequency_hz = db.Column(db.Float, nullable=False)
    mode_type = db.Column(db.String(16), nullable=False)
    eff_mass_frac_x = db.Column(db.Float, nullable=False)
    eff_mass_frac_y = db.Column(db.Float, nullable=False)
    eff_mass_frac_z = db.Column(db.Float, nullable=False)
    residual = db.Column(db.Float, nullable=False)
    shape = db.Column(JSON, nullable=False)
    __table_args__ = (
        UniqueConstraint("structural_model_id", "mode_number", name="uq_modal_mode"),
        CheckConstraint("frequency_hz > 0", name="modal_frequency_positive"),
        CheckConstraint("mode_number >= 1", name="modal_number_positive"),
    )


class VibrationRun(db.Model):
    __tablename__ = "vibration_runs"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    structural_model_id = db.Column(db.Integer, db.ForeignKey("structural_models.id", ondelete="CASCADE"))
    run_type = db.Column(db.String(12), nullable=False)
    phase = db.Column(db.String(12), nullable=False)          # pre | post
    axis = db.Column(db.String(1), nullable=False)
    fs_hz = db.Column(db.Float, nullable=False)
    sample_count = db.Column(db.Integer, nullable=False)
    duration_s = db.Column(db.Float, nullable=False)
    units = db.Column(JSON, nullable=False)
    excitation = db.Column(JSON, nullable=False)
    storage = db.Column(db.String(8), nullable=False)          # rows | npz
    file_path = db.Column(db.String(260))                      # relative to project root, server-controlled
    file_checksum = db.Column(db.String(64))
    summary = db.Column(JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    samples = db.relationship("VibrationSample", cascade="all, delete-orphan", passive_deletes=True)
    __table_args__ = (
        CheckConstraint(_in("run_type", RUN_TYPES), name="run_type_valid"),
        CheckConstraint(_in("axis", ("X", "Y", "Z")), name="axis_valid"),
        CheckConstraint(_in("storage", ("rows", "npz")), name="storage_valid"),
        CheckConstraint("fs_hz > 0 AND sample_count > 0 AND duration_s > 0", name="run_positive"),
        Index("ix_vib_campaign_type", "campaign_id", "run_type"),
    )

    def to_dict(self):
        return {"id": self.id, "campaign_id": self.campaign_id, "structural_model_id": self.structural_model_id,
                "run_type": self.run_type, "phase": self.phase, "axis": self.axis, "fs_hz": self.fs_hz,
                "sample_count": self.sample_count, "duration_s": self.duration_s, "units": self.units,
                "excitation": self.excitation, "storage": self.storage, "file_path": self.file_path,
                "file_checksum": self.file_checksum, "summary": self.summary, "created_at": iso_utc(self.created_at)}


class VibrationSample(db.Model):
    """Row storage for manageable vibration runs (<= ROW_STORAGE_LIMIT samples); larger runs use NPZ files."""
    __tablename__ = "vibration_samples"
    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("vibration_runs.id", ondelete="CASCADE"), nullable=False)
    sample_index = db.Column(db.Integer, nullable=False)
    time_s = db.Column(db.Float, nullable=False)
    base_accel = db.Column(db.Float, nullable=False)
    rel_disp = db.Column(db.Float, nullable=False)
    rel_vel = db.Column(db.Float)
    abs_accel = db.Column(db.Float, nullable=False)
    __table_args__ = (
        UniqueConstraint("run_id", "sample_index", name="uq_vib_sample"),
        Index("ix_vib_run_index", "run_id", "sample_index"),
    )


class QualificationResult(db.Model):
    __tablename__ = "qualification_results"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    criterion_id = db.Column(db.String(16), nullable=False)
    description = db.Column(db.String(160), nullable=False)
    metric = db.Column(db.String(48), nullable=False)
    value_text = db.Column(db.String(64))
    value_num = db.Column(db.Float)
    limit_text = db.Column(db.String(64), nullable=False)
    unit = db.Column(db.String(12), nullable=False)
    operator = db.Column(db.String(4), nullable=False)
    status = db.Column(db.String(12), nullable=False)
    required = db.Column(db.Boolean, nullable=False, default=True)
    explanation = db.Column(db.Text, nullable=False)
    source = db.Column(db.String(120), nullable=False)
    __table_args__ = (
        UniqueConstraint("campaign_id", "criterion_id", name="uq_qual_criterion"),
        CheckConstraint(_in("status", QUAL_STATUS), name="qual_status_valid"),
    )

    def to_dict(self):
        return {"criterion_id": self.criterion_id, "description": self.description, "metric": self.metric,
                "value": self.value_num if self.value_num is not None else self.value_text, "limit": self.limit_text,
                "unit": self.unit, "operator": self.operator, "status": self.status, "required": self.required,
                "explanation": self.explanation, "source": self.source}


class ReportMetadata(db.Model):
    __tablename__ = "report_metadata"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    artifact_key = db.Column(db.String(64), nullable=False)
    artifact_type = db.Column(db.String(12), nullable=False)    # pdf | csv | json | npz | zip | png
    title = db.Column(db.String(160), nullable=False)
    file_path = db.Column(db.String(260), nullable=False)       # relative to project root
    checksum = db.Column(db.String(64), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    record_count = db.Column(db.Integer)
    meta = db.Column(JSON)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("campaign_id", "artifact_key", name="uq_report_artifact"),
        CheckConstraint("size_bytes >= 0", name="size_nonneg"),
    )

    def to_dict(self):
        return {"id": self.id, "campaign_id": self.campaign_id, "key": self.artifact_key, "type": self.artifact_type,
                "title": self.title, "file_path": self.file_path, "checksum": self.checksum,
                "size_bytes": self.size_bytes, "record_count": self.record_count, "meta": self.meta,
                "created_at": iso_utc(self.created_at)}


# Tables a client may browse through /api/database/records/<table>. Explicit allowlist; no arbitrary SQL.
BROWSABLE = {
    "satellites": Satellite, "campaigns": Campaign, "campaign_stages": CampaignStage,
    "sensor_definitions": SensorDefinition, "telemetry_batches": TelemetryBatch, "raw_telemetry": RawTelemetry,
    "processed_telemetry": ProcessedTelemetry, "health_samples": HealthSample, "ground_truth_faults": GroundTruthFault,
    "anomaly_events": AnomalyEvent, "anomaly_evaluations": AnomalyEvaluation, "structural_models": StructuralModel,
    "structural_calculations": StructuralCalculation, "modal_results": ModalResult, "vibration_runs": VibrationRun,
    "vibration_samples": VibrationSample, "qualification_results": QualificationResult,
    "report_metadata": ReportMetadata,
}
TABLE_DESCRIPTIONS = {
    "satellites": "Satellite identity and current configuration",
    "campaigns": "Qualification / analysis campaigns with state, progress and immutable config snapshots",
    "campaign_stages": "Per-stage execution log of each campaign",
    "sensor_definitions": "Health sensor units and nested normal / warning / critical limits",
    "telemetry_batches": "One row per telemetry ingestion (checksum prevents duplicates)",
    "raw_telemetry": "Immutable raw measurements (sample x sensor)",
    "processed_telemetry": "Cleaned / filtered values, rolling statistics, quality and threshold state",
    "health_samples": "Aggregated health state per sample",
    "ground_truth_faults": "Synthetic injected-fault labels (never used by detectors)",
    "anomaly_events": "Detected anomaly events from the three methods",
    "anomaly_evaluations": "Detection metrics vs. ground truth",
    "structural_models": "Pre/post structural model instances with key properties",
    "structural_calculations": "Traceable engineering calculations (formula, substitution, result)",
    "modal_results": "Natural frequencies, mode types, effective masses and shapes",
    "vibration_runs": "Vibration simulation metadata, storage location and checksum",
    "vibration_samples": "Row-stored vibration time series for manageable runs",
    "qualification_results": "Simulated qualification criteria results",
    "report_metadata": "Generated reports and datasets (path, checksum, size)",
}
