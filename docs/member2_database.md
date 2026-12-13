# Member 2 — Telemetry archive database

Code: `backend/app/database/`. Schema: [database_design.md](database_design.md). Columns: [data_dictionary.md](data_dictionary.md).

| File | Purpose |
|---|---|
| `models.py` | 18 SQLAlchemy tables with CHECK constraints, unique keys and indexes. Also defines the browse allow-list. |
| `archive_service.py` | All writes: raw batches (checksum, duplicate protection), processed data, health, truth, events, evaluations, structural results, vibration runs (rows or NPZ), qualification results, artifacts. |
| `repositories.py` | Reads: filtered, paginated browsing; statistics; campaign comparison. |
| `export_service.py` | CSV/JSON exports with a `.meta.json` provenance file, and a ZIP of all campaign files with a manifest. |
| `initialization.py` | Seed reference data (satellite, sensors), mark interrupted jobs, create folders, online backup. |

## Storage choices

- **Long format** for telemetry: one row per (sample, sensor). Adding a sensor needs no schema change, and indexes on `(campaign_id, phase, sensor_id, sample_index)` keep queries fast.
- **Raw is immutable**: preprocessing writes to `processed_telemetry`.
- **Vibration**: runs up to 20 000 samples are stored as rows in `vibration_samples`. Larger runs go to compressed `.npz` files, and the checksum is verified on every read.
- **Backup** uses SQLite's online backup API, so it is safe while the app runs. Output goes to `results/backups/`.

## Interfaces

- `GET /api/database/tables`, `/records/<table>` take filters: campaign_id, sensor_id, phase, severity, method, status, from/to and text search, with pagination.
- `GET /api/database/export/<table>?format=csv|json` uses the same filters (limit 500 000 rows).
- `POST /api/database/backup`, `GET /api/database/integrity` (runs `PRAGMA integrity_check` and checks foreign keys), `GET /api/database/performance`.

There is no free-form SQL endpoint. Table names are checked against the allow-list, and all values are bound parameters.

## Measured performance

Measured by `scripts/validate_project.py` on the development laptop. See `results/validation/db_performance.json` for the current numbers.

- 11 000 records inserted in 0.16 s; 110 000 records in 1.97 s (about 56 000 records/s).
- Filtered, paginated page: about 44 ms. Loading a full telemetry phase: about 0.46 s.
