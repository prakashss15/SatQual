# Data dictionary

Generated from the SQLAlchemy models by `scripts/generate_db_docs.py`.

## satellites

Satellite identity and current configuration

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | VARCHAR(32) | no | PK |  |
| name | VARCHAR(80) | no |  |  |
| sat_type | VARCHAR(80) | no |  |  |
| target_mass_kg | FLOAT | no |  |  |
| config | JSON | no |  |  |
| created_at | DATETIME | no |  |  |
| updated_at | DATETIME | no |  |  |

Checks: `target_mass_kg > 0`

## sensor_definitions

Health sensor units and nested normal / warning / critical limits

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | VARCHAR(32) | no | PK |  |
| name | VARCHAR(80) | no |  |  |
| unit | VARCHAR(16) | no |  |  |
| subsystem | VARCHAR(16) | no |  |  |
| noise_sigma | FLOAT | no |  |  |
| normal_min | FLOAT | no |  |  |
| normal_max | FLOAT | no |  |  |
| warning_min | FLOAT | no |  |  |
| warning_max | FLOAT | no |  |  |
| critical_min | FLOAT | no |  |  |
| critical_max | FLOAT | no |  |  |

Checks: `critical_min < warning_min AND warning_min <= normal_min AND normal_min < normal_max AND normal_max <= warning_max AND warning_max < critical_max`; `noise_sigma >= 0`

## campaigns

Qualification / analysis campaigns with state, progress and immutable config snapshots

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| code | VARCHAR(40) | no |  |  |
| satellite_id | VARCHAR(32) | no | FK → satellites.id |  |
| name | VARCHAR(120) | no |  |  |
| kind | VARCHAR(20) | no |  |  |
| scenario | VARCHAR(20) | no |  |  |
| telemetry_scenario | VARCHAR(10) | no |  |  |
| data_source | VARCHAR(12) | no |  |  |
| seed | INTEGER | no |  |  |
| status | VARCHAR(12) | no |  |  |
| current_stage | VARCHAR(80) | yes |  |  |
| stage_index | INTEGER | no |  |  |
| stage_total | INTEGER | no |  |  |
| progress_pct | FLOAT | no |  |  |
| error_message | TEXT | yes |  |  |
| options | JSON | no |  |  |
| satellite_snapshot | JSON | yes |  |  |
| sensor_limits_snapshot | JSON | yes |  |  |
| qualification_snapshot | JSON | yes |  |  |
| summary | JSON | yes |  |  |
| qualification_status | VARCHAR(12) | yes |  |  |
| created_at | DATETIME | no |  |  |
| started_at | DATETIME | yes |  |  |
| finished_at | DATETIME | yes |  |  |

Checks: `status IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED', 'INTERRUPTED')`; `progress_pct >= 0 AND progress_pct <= 100`; `telemetry_scenario IN ('ground', 'orbit')`; `data_source IN ('synthetic', 'uploaded')`; `qualification_status IS NULL OR qualification_status IN ('PASS', 'FAIL', 'INCONCLUSIVE')`

## anomaly_evaluations

Detection metrics vs. ground truth

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| phase | VARCHAR(12) | no |  |  |
| method | VARCHAR(20) | no |  |  |
| available | BOOLEAN | no |  |  |
| tp | INTEGER | yes |  |  |
| fp | INTEGER | yes |  |  |
| tn | INTEGER | yes |  |  |
| fn | INTEGER | yes |  |  |
| accuracy | FLOAT | yes |  |  |
| precision | FLOAT | yes |  |  |
| recall | FLOAT | yes |  |  |
| f1 | FLOAT | yes |  |  |
| false_positive_rate | FLOAT | yes |  |  |
| truth_events | INTEGER | yes |  |  |
| detected_events | INTEGER | yes |  |  |
| false_positive_events | INTEGER | yes |  |  |
| mean_delay_s | FLOAT | yes |  |  |
| details | JSON | yes |  |  |
| note | TEXT | yes |  |  |

Checks: `method IN ('threshold', 'statistical', 'isolation_forest', 'combined_any')`

## anomaly_events

Detected anomaly events from the three methods

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| phase | VARCHAR(12) | no |  |  |
| sensor_id | VARCHAR(32) | yes | FK → sensor_definitions.id |  |
| method | VARCHAR(20) | no |  |  |
| severity | VARCHAR(10) | no |  |  |
| start_index | INTEGER | no |  |  |
| end_index | INTEGER | no |  |  |
| detection_index | INTEGER | no |  |  |
| start_ts | DATETIME | no |  |  |
| end_ts | DATETIME | no |  |  |
| duration_s | FLOAT | no |  |  |
| observed_value | FLOAT | yes |  |  |
| expected_range | VARCHAR(120) | yes |  |  |
| score | FLOAT | yes |  |  |
| explanation | TEXT | no |  |  |

Checks: `end_index >= start_index AND duration_s > 0`; `severity IN ('WARNING', 'CRITICAL')`; `method IN ('threshold', 'statistical', 'isolation_forest')`

## campaign_stages

Per-stage execution log of each campaign

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| stage_index | INTEGER | no |  |  |
| name | VARCHAR(80) | no |  |  |
| status | VARCHAR(12) | no |  |  |
| started_at | DATETIME | yes |  |  |
| finished_at | DATETIME | yes |  |  |
| duration_s | FLOAT | yes |  |  |
| message | TEXT | yes |  |  |

Checks: `status IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED', 'SKIPPED')`

## ground_truth_faults

Synthetic injected-fault labels (never used by detectors)

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| phase | VARCHAR(12) | no |  |  |
| fault_code | VARCHAR(48) | no |  |  |
| fault_type | VARCHAR(32) | no |  |  |
| sensor_id | VARCHAR(32) | no | FK → sensor_definitions.id |  |
| start_index | INTEGER | no |  |  |
| end_index | INTEGER | no |  |  |
| effect_end_index | INTEGER | no |  |  |
| start_ts | DATETIME | no |  |  |
| end_ts | DATETIME | no |  |  |
| duration_s | FLOAT | no |  |  |
| severity | VARCHAR(10) | no |  |  |
| label | VARCHAR(64) | no |  |  |
| group_code | VARCHAR(32) | yes |  |  |
| affected_runs | JSON | no |  |  |

Checks: `severity IN ('warning', 'critical')`; `end_index >= start_index AND effect_end_index >= end_index`

## health_samples

Aggregated health state per sample

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| phase | VARCHAR(12) | no |  |  |
| sample_index | INTEGER | no |  |  |
| timestamp | DATETIME | no |  |  |
| state | VARCHAR(10) | no |  |  |
| reason | VARCHAR(400) | yes |  |  |
| iforest_score | FLOAT | yes |  |  |

Checks: `state IN ('NORMAL', 'WARNING', 'CRITICAL', 'UNKNOWN')`

## qualification_results

Simulated qualification criteria results

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| criterion_id | VARCHAR(16) | no |  |  |
| description | VARCHAR(160) | no |  |  |
| metric | VARCHAR(48) | no |  |  |
| value_text | VARCHAR(64) | yes |  |  |
| value_num | FLOAT | yes |  |  |
| limit_text | VARCHAR(64) | no |  |  |
| unit | VARCHAR(12) | no |  |  |
| operator | VARCHAR(4) | no |  |  |
| status | VARCHAR(12) | no |  |  |
| required | BOOLEAN | no |  |  |
| explanation | TEXT | no |  |  |
| source | VARCHAR(120) | no |  |  |

Checks: `status IN ('PASS', 'FAIL', 'INCONCLUSIVE')`

## report_metadata

Generated reports and datasets (path, checksum, size)

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| artifact_key | VARCHAR(64) | no |  |  |
| artifact_type | VARCHAR(12) | no |  |  |
| title | VARCHAR(160) | no |  |  |
| file_path | VARCHAR(260) | no |  |  |
| checksum | VARCHAR(64) | no |  |  |
| size_bytes | INTEGER | no |  |  |
| record_count | INTEGER | yes |  |  |
| meta | JSON | yes |  |  |
| created_at | DATETIME | no |  |  |

Checks: `size_bytes >= 0`

## structural_models

Pre/post structural model instances with key properties

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| satellite_id | VARCHAR(32) | no | FK → satellites.id |  |
| label | VARCHAR(12) | no |  |  |
| stiffness_factor | FLOAT | no |  |  |
| damping_ratio | FLOAT | no |  |  |
| total_mass_kg | FLOAT | no |  |  |
| cg_x_m | FLOAT | no |  |  |
| cg_y_m | FLOAT | no |  |  |
| cg_z_m | FLOAT | no |  |  |
| n_elements | INTEGER | no |  |  |
| summary | JSON | no |  |  |
| created_at | DATETIME | no |  |  |

Checks: `total_mass_kg > 0`; `damping_ratio > 0 AND damping_ratio < 1`; `stiffness_factor > 0 AND stiffness_factor <= 1.5`

## telemetry_batches

One row per telemetry ingestion (checksum prevents duplicates)

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| phase | VARCHAR(12) | no |  |  |
| source | VARCHAR(12) | no |  |  |
| record_count | INTEGER | no |  |  |
| sample_count | INTEGER | no |  |  |
| checksum | VARCHAR(64) | no |  |  |
| scenario | VARCHAR(10) | no |  |  |
| seed | INTEGER | yes |  |  |
| sampling_interval_s | FLOAT | no |  |  |
| created_at | DATETIME | no |  |  |

Checks: `record_count >= 0 AND sample_count >= 0`; `phase IN ('baseline', 'post_test', 'standalone', 'reference', 'uploaded')`; `source IN ('synthetic', 'uploaded')`

## modal_results

Natural frequencies, mode types, effective masses and shapes

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| structural_model_id | INTEGER | no | FK → structural_models.id |  |
| mode_number | INTEGER | no |  |  |
| frequency_hz | FLOAT | no |  |  |
| mode_type | VARCHAR(16) | no |  |  |
| eff_mass_frac_x | FLOAT | no |  |  |
| eff_mass_frac_y | FLOAT | no |  |  |
| eff_mass_frac_z | FLOAT | no |  |  |
| residual | FLOAT | no |  |  |
| shape | JSON | no |  |  |

Checks: `mode_number >= 1`; `frequency_hz > 0`

## processed_telemetry

Cleaned / filtered values, rolling statistics, quality and threshold state

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| batch_id | INTEGER | no | FK → telemetry_batches.id |  |
| sensor_id | VARCHAR(32) | no | FK → sensor_definitions.id |  |
| phase | VARCHAR(12) | no |  |  |
| sample_index | INTEGER | no |  |  |
| timestamp | DATETIME | no |  |  |
| value_clean | FLOAT | yes |  |  |
| value_ma | FLOAT | yes |  |  |
| value_median | FLOAT | yes |  |  |
| rolling_mean | FLOAT | yes |  |  |
| rolling_std | FLOAT | yes |  |  |
| rolling_min | FLOAT | yes |  |  |
| rolling_max | FLOAT | yes |  |  |
| rolling_rms | FLOAT | yes |  |  |
| robust_z | FLOAT | yes |  |  |
| quality_flag | VARCHAR(14) | no |  |  |
| threshold_state | INTEGER | no |  |  |
| sensor_health | VARCHAR(10) | no |  |  |

Checks: `threshold_state IN (0, 1, 2)`; `quality_flag IN ('OK', 'INTERPOLATED', 'MISSING', 'INVALID')`

## raw_telemetry

Immutable raw measurements (sample x sensor)

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| batch_id | INTEGER | no | FK → telemetry_batches.id |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| satellite_id | VARCHAR(32) | no | FK → satellites.id |  |
| sensor_id | VARCHAR(32) | no | FK → sensor_definitions.id |  |
| phase | VARCHAR(12) | no |  |  |
| sample_index | INTEGER | no |  |  |
| timestamp | DATETIME | no |  |  |
| value | FLOAT | yes |  |  |
| quality | VARCHAR(12) | no |  |  |
| scenario | VARCHAR(10) | no |  |  |

Checks: `sample_index >= 0`

## structural_calculations

Traceable engineering calculations (formula, substitution, result)

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| structural_model_id | INTEGER | no | FK → structural_models.id |  |
| category | VARCHAR(20) | no |  |  |
| name | VARCHAR(120) | no |  |  |
| symbol | VARCHAR(24) | no |  |  |
| formula | VARCHAR(200) | no |  |  |
| substitution | TEXT | no |  |  |
| value | FLOAT | no |  |  |
| unit | VARCHAR(16) | no |  |  |
| assumption | TEXT | yes |  |  |

## vibration_runs

Vibration simulation metadata, storage location and checksum

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| campaign_id | INTEGER | no | FK → campaigns.id |  |
| structural_model_id | INTEGER | yes | FK → structural_models.id |  |
| run_type | VARCHAR(12) | no |  |  |
| phase | VARCHAR(12) | no |  |  |
| axis | VARCHAR(1) | no |  |  |
| fs_hz | FLOAT | no |  |  |
| sample_count | INTEGER | no |  |  |
| duration_s | FLOAT | no |  |  |
| units | JSON | no |  |  |
| excitation | JSON | no |  |  |
| storage | VARCHAR(8) | no |  |  |
| file_path | VARCHAR(260) | yes |  |  |
| file_checksum | VARCHAR(64) | yes |  |  |
| summary | JSON | no |  |  |
| created_at | DATETIME | no |  |  |

Checks: `storage IN ('rows', 'npz')`; `run_type IN ('free', 'sine_sweep', 'random')`; `axis IN ('X', 'Y', 'Z')`; `fs_hz > 0 AND sample_count > 0 AND duration_s > 0`

## vibration_samples

Row-stored vibration time series for manageable runs

| Column | Type | Null | Key | Notes |
|---|---|---|---|---|
| id | INTEGER | no | PK |  |
| run_id | INTEGER | no | FK → vibration_runs.id |  |
| sample_index | INTEGER | no |  |  |
| time_s | FLOAT | no |  |  |
| base_accel | FLOAT | no |  |  |
| rel_disp | FLOAT | no |  |  |
| rel_vel | FLOAT | yes |  |  |
| abs_accel | FLOAT | no |  |  |
