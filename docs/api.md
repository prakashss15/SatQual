# REST API

Base URL `http://127.0.0.1:5000/api`. Every JSON response is `{"ok": true, "data": ...}`, or `{"ok": false, "error": "...", "details": [...]}` with status 400/404/409/413/415/422/429/500.

## System and satellite

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Backend and database status, active jobs |
| GET | `/overview` | Dashboard data (latest campaign, mass, frequency, health, DB stats, telemetry) |
| GET/POST | `/satellites` | List / create (`{id, name, type, target_mass_kg, config_overrides}`) |
| GET/PUT | `/satellites/<id>` | Read / update |

## Telemetry and anomalies (Member 1)

| Method | Path | Description |
|---|---|---|
| POST | `/telemetry/generate` | `{name, n_samples 100–50000, dt_s, seed, scenario ground/orbit, faults:[{fault_type, sensor, start_index, duration_samples, severity}], process}` |
| POST | `/telemetry/upload` | multipart `file` (CSV, `timestamp` + sensor columns, ≤100 000 rows), `scenario`, `name` |
| POST | `/telemetry/process` | `{campaign_id, phase}` re-runs preprocessing |
| GET | `/telemetry` | `campaign_id, phase, sensors, max_points, from, to` gives downsampled series; `mode=records` gives paginated raw rows |
| GET | `/telemetry/statistics` | Per-sensor SQL statistics |
| GET | `/telemetry/sensors`, `/telemetry/fault-types` | Reference data |
| POST | `/anomalies/detect` | `{campaign_id, phase}` re-runs the detectors |
| GET | `/anomalies` | Events (`campaign_id, method, severity, sensor_id, phase, page`) |
| GET | `/anomalies/evaluation` | Metrics per phase and method |

## Structure and vibration (Member 3)

| Method | Path | Description |
|---|---|---|
| GET | `/structural/geometry` | Parts, CG, envelope for the 3D view |
| POST | `/structural/calculate` | `{overrides, stiffness_factor, damping_ratio}` gives mass, stiffness and stress with calculation records |
| POST | `/structural/modal` | Modes, checks, benchmark, SDOF comparison |
| POST | `/vibration/free` | `{axis, initial_displacement_m, duration_s, fs_hz, ...}` |
| POST | `/vibration/sine-sweep` | `{axis, f_start_hz, f_end_hz, amplitude_g, sweep_type}` |
| POST | `/vibration/random` | `{axis, psd_breakpoints_hz_g2, fs_hz, duration_s, seed}`; also returns FFT and PSD |
| GET | `/vibration/runs`, `/vibration/runs/<id>` | Archived runs (checksum verified) |

## Campaigns

| Method | Path | Description |
|---|---|---|
| POST | `/campaigns` | `{name, scenario healthy/degraded, seed, telemetry_scenario, n_samples, run}` starts a background run |
| GET | `/campaigns` | Filters `kind, status, scenario` |
| GET | `/campaigns/stages` | The 27 stage names |
| GET | `/campaigns/compare?ids=1,2` | Side-by-side summary |
| GET | `/campaigns/<id>`, `/<id>/status`, `/<id>/results` | Details, progress, results (results only when COMPLETED, otherwise 409) |
| POST | `/campaigns/<id>/run` | Re-submit |
| GET | `/campaigns/<id>/series/<key>` | Plot data from generated CSVs (`sine_sweep, psd_results, fft_spectrum, free_vibration, modal_frequencies, pre_post_comparison, random_vibration`) |

## Database, reports (Member 2)

| Method | Path | Description |
|---|---|---|
| GET | `/database/statistics`, `/database/tables`, `/database/schema` | Counts, table list with columns, Mermaid ER |
| GET | `/database/records/<table>` | Allow-listed table browse with filters and pagination |
| GET | `/database/export/<table>?format=csv\|json` | Filtered export |
| POST | `/database/backup` | Online backup to `results/backups/` |
| GET | `/database/performance`, `/database/integrity` | Benchmark JSON, integrity and FK check |
| GET | `/reports/<id>` | PDF report |
| GET | `/reports/<id>/artifacts`, `/reports/<id>/files/<key>` | Generated files (checksum verified) |
| GET | `/exports/<id>` | ZIP of all campaign files with manifest |
