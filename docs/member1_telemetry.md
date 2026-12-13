# Member 1 — Telemetry, anomaly detection and health monitoring

Code: `backend/app/telemetry/`. Configuration: `configs/sensor_limits.yaml`.

| File | Purpose |
|---|---|
| `sensor_simulator.py` | Generates the 11 sensor channels at 1 s steps: orbit illumination, thermal response, battery, solar, accelerometers. |
| `fault_injection.py` | Injects 11 fault types and returns measured data, a ground-truth table and a per-sample truth mask. |
| `preprocessing.py` | Validates timestamps, sorts, removes duplicates, marks invalid values, interpolates short gaps, and computes features and statistics. Writes a log of every action. |
| `anomaly_detection.py` | The three detectors and the merging of flagged samples into events. |
| `health_monitor.py` | Per-sample NORMAL / WARNING / CRITICAL / UNKNOWN state and overall functional status. |
| `evaluation.py` | Compares detections with ground truth. |
| `pipeline.py` | Runs all of the above in order. |

## Sensors

`obc_temp`, `battery_temp`, `payload_temp` (°C); `battery_voltage` (V); `battery_current` (A, + = discharge); `battery_soc` (%); `solar_voltage` (V); `solar_current` (A); `accel_x/y/z` (m/s²).

On the ground the accelerometer Z channel reads about +9.81 m/s². In orbit it reads about 0, and the scenario override in the YAML moves the accel_z limits accordingly.

## Fault types

`battery_overheating`, `obc_overheating`, `battery_undervoltage`, `excessive_current`, `abnormal_discharge` are physical faults. They change the simulated physics, so other channels react too.

`sensor_drift`, `sensor_spike`, `missing_measurements`, `stuck_sensor`, `excessive_vibration` are sensor faults. They change only the measurement.

`multiple` combines several faults.

Ground truth for a physical fault covers the injection window plus the recovery tail, ending when the primary channel has recovered 90 % of the way back. Without the tail, a detector that correctly flags a still-hot battery would be wrongly counted as a false positive.

## Detectors

| Method | Rule | Strength | Weakness |
|---|---|---|---|
| Threshold | Value outside the warning/critical limits for ≥ 3 consecutive samples; returns to normal only 2 % inside the limit (hysteresis). Also flags stuck values (20 identical samples). | Simple, explainable, no false alarms on healthy data | Misses faults that stay inside the limits (drift, early overheating) |
| Statistical | Robust z = (x − median) / (1.4826·MAD) over the **preceding** 40 samples; \|z\| > 6 is flagged. | Catches sudden changes inside the limits | Some false alarms at natural transitions (eclipse entry and exit) |
| Isolation Forest | scikit-learn model trained on a separate **healthy reference run** (12 000 samples). Its threshold is the 99.5 % quantile of the reference scores. Features: levels (SOC excluded) and first differences. | Multi-channel and unsupervised | Less explainable, and depends on how representative the reference run is |

The model is never trained on the data it is tested on.

## Evaluation

- Per sample: a confusion matrix over "any sensor anomalous", giving precision, recall, F1 and false-positive rate. If a metric is undefined, for example precision with no detections, it is stored as **null** and shown as "—", never as 0.
- Per event: a truth event counts as detected if any detection overlaps it within a 30-sample tolerance. The detection delay is also reported.
- Uploaded CSV data has no ground truth, so evaluation is marked unavailable.

## Typical result

From `scripts/generate_demo_data.py`, faulty dataset, seed fixed: the threshold detector achieved precision 0.999 and recall 0.68, and detected 11 of 13 truth events. These numbers depend on the seed and the configuration. The `anomaly_evaluations` table stores the real values for every run.
