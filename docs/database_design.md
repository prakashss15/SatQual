# Database design (Member 2)

SQLite file `data/satqual.db`. Every connection sets `foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=10000`, `synchronous=NORMAL`. The schema is created by the Alembic migration in `backend/migrations/` (`flask db upgrade`).

18 tables. Generated from the models by `scripts/generate_db_docs.py`.

## Entity-relationship diagram

```mermaid
erDiagram
    satellites ||--o{ campaigns : "satellite_id"
    campaigns ||--o{ anomaly_evaluations : "campaign_id"
    sensor_definitions ||--o{ anomaly_events : "sensor_id"
    campaigns ||--o{ anomaly_events : "campaign_id"
    campaigns ||--o{ campaign_stages : "campaign_id"
    sensor_definitions ||--o{ ground_truth_faults : "sensor_id"
    campaigns ||--o{ ground_truth_faults : "campaign_id"
    campaigns ||--o{ health_samples : "campaign_id"
    campaigns ||--o{ qualification_results : "campaign_id"
    campaigns ||--o{ report_metadata : "campaign_id"
    satellites ||--o{ structural_models : "satellite_id"
    campaigns ||--o{ structural_models : "campaign_id"
    campaigns ||--o{ telemetry_batches : "campaign_id"
    structural_models ||--o{ modal_results : "structural_model_id"
    telemetry_batches ||--o{ processed_telemetry : "batch_id"
    campaigns ||--o{ processed_telemetry : "campaign_id"
    sensor_definitions ||--o{ processed_telemetry : "sensor_id"
    campaigns ||--o{ raw_telemetry : "campaign_id"
    sensor_definitions ||--o{ raw_telemetry : "sensor_id"
    satellites ||--o{ raw_telemetry : "satellite_id"
    telemetry_batches ||--o{ raw_telemetry : "batch_id"
    structural_models ||--o{ structural_calculations : "structural_model_id"
    structural_models ||--o{ vibration_runs : "structural_model_id"
    campaigns ||--o{ vibration_runs : "campaign_id"
    vibration_runs ||--o{ vibration_samples : "run_id"
    satellites {
        VARCHAR id PK
        VARCHAR name
        VARCHAR sat_type
        FLOAT target_mass_kg
        JSON config
        DATETIME created_at
        DATETIME updated_at
    }
    sensor_definitions {
        VARCHAR unit
        VARCHAR subsystem
        FLOAT noise_sigma
        FLOAT normal_min
        FLOAT normal_max
        FLOAT warning_min
        FLOAT warning_max
        FLOAT critical_min
        FLOAT critical_max
    campaigns {
        INTEGER id PK
        VARCHAR code
        VARCHAR satellite_id FK
        VARCHAR kind
        VARCHAR scenario
        VARCHAR telemetry_scenario
        VARCHAR data_source
        INTEGER seed
        VARCHAR status
        VARCHAR current_stage
        INTEGER stage_index
        INTEGER stage_total
        FLOAT progress_pct
        TEXT error_message
        JSON options
        JSON satellite_snapshot
        JSON sensor_limits_snapshot
        JSON qualification_snapshot
        JSON summary
        VARCHAR qualification_status
        DATETIME started_at
        DATETIME finished_at
    anomaly_evaluations {
        INTEGER campaign_id FK
        VARCHAR phase
        VARCHAR method
        BOOLEAN available
        INTEGER tp
        INTEGER fp
        INTEGER tn
        INTEGER fn
        FLOAT accuracy
        FLOAT precision
        FLOAT recall
        FLOAT f1
        FLOAT false_positive_rate
        INTEGER truth_events
        INTEGER detected_events
        INTEGER false_positive_events
        FLOAT mean_delay_s
        JSON details
        TEXT note
    anomaly_events {
        VARCHAR sensor_id FK
        VARCHAR severity
        INTEGER start_index
        INTEGER end_index
        INTEGER detection_index
        DATETIME start_ts
        DATETIME end_ts
        FLOAT duration_s
        FLOAT observed_value
        VARCHAR expected_range
        FLOAT score
        TEXT explanation
    campaign_stages {
        TEXT message
    ground_truth_faults {
        VARCHAR fault_code
        VARCHAR fault_type
        INTEGER effect_end_index
        VARCHAR label
        VARCHAR group_code
        JSON affected_runs
    health_samples {
        INTEGER sample_index
        DATETIME timestamp
        VARCHAR state
        VARCHAR reason
        FLOAT iforest_score
    qualification_results {
        VARCHAR criterion_id
        VARCHAR description
        VARCHAR metric
        VARCHAR value_text
        FLOAT value_num
        VARCHAR limit_text
        VARCHAR operator
        BOOLEAN required
        VARCHAR source
    report_metadata {
        VARCHAR artifact_key
        VARCHAR artifact_type
        VARCHAR title
        VARCHAR file_path
        VARCHAR checksum
        INTEGER size_bytes
        INTEGER record_count
        JSON meta
    structural_models {
        FLOAT stiffness_factor
        FLOAT damping_ratio
        FLOAT total_mass_kg
        FLOAT cg_x_m
        FLOAT cg_y_m
        FLOAT cg_z_m
        INTEGER n_elements
    telemetry_batches {
        INTEGER sample_count
        FLOAT sampling_interval_s
    modal_results {
        INTEGER structural_model_id FK
        INTEGER mode_number
        FLOAT frequency_hz
        VARCHAR mode_type
        FLOAT eff_mass_frac_x
        FLOAT eff_mass_frac_y
        FLOAT eff_mass_frac_z
        FLOAT residual
        JSON shape
    processed_telemetry {
        INTEGER batch_id FK
        FLOAT value_clean
        FLOAT value_ma
        FLOAT value_median
        FLOAT rolling_mean
        FLOAT rolling_std
        FLOAT rolling_min
        FLOAT rolling_max
        FLOAT rolling_rms
        FLOAT robust_z
        VARCHAR quality_flag
        INTEGER threshold_state
        VARCHAR sensor_health
    raw_telemetry {
        FLOAT value
        VARCHAR quality
    structural_calculations {
        VARCHAR category
        VARCHAR symbol
        VARCHAR formula
        TEXT substitution
        TEXT assumption
    vibration_runs {
        VARCHAR run_type
        VARCHAR axis
        FLOAT fs_hz
        JSON units
        JSON excitation
        VARCHAR storage
        VARCHAR file_checksum
    vibration_samples {
        INTEGER run_id FK
        FLOAT time_s
        FLOAT base_accel
        FLOAT rel_disp
        FLOAT rel_vel
        FLOAT abs_accel
```

## Design rules

- Raw telemetry is immutable; cleaned values live in `processed_telemetry`.
- Each telemetry batch has a SHA-256 checksum; the same data cannot be ingested twice.
- Deleting a campaign cascades to all its rows; reference tables (satellites, sensors) are RESTRICT.
- CHECK constraints guard enumerations (status, severity, phase) and value ranges.
- Vibration runs up to 20 000 samples are stored as rows; larger runs as compressed NPZ files (path + checksum in `vibration_runs`).
- The API browses only an allow-list of tables with parameterised filters; no free-form SQL.
