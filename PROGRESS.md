# SatQual — Development Progress

_Last updated: 2026-12-14_

## Implementation plan

| Phase | Scope | Status |
|---|---|---|
| 1 Foundation | Workspace inspection, repo structure, Flask factory, SQLite, React/Vite, YAML configs | done |
| 2 Engineering + telemetry foundations | Geometry, mass properties, stiffness/stress, telemetry simulator, fault injection | done |
| 3 Database | SQLAlchemy models, Alembic migration, repositories, archive queries, DB tests | done |
| 4 Telemetry analysis | Preprocessing, threshold / rolling-robust-z / Isolation Forest, health, evaluation | done |
| 5 Structural dynamics | SDOF (Rayleigh), 6-DOF/node beam FE modal model, free / sine / random vibration, FFT, PSD | done |
| 6 Integration | Campaign engine (27 stages), background executor, REST API | done |
| 7 Frontend | 12 pages, Plotly graphs, Three.js model, database explorer | done |
| 8 Deliverables | Datasets, PDF reports, ZIP exports, demo campaigns | done |
| 9 Validation | Pytest, numerical benchmarks, E2E campaign, persistence check | done |
| 10 Delivery | Documentation, setup/start scripts, demo guide | done |

## Decisions

- The workspace held an earlier FastAPI + MongoDB prototype. The new specification forbids both, so those files were
  moved to `_legacy_prototype/` (kept for reference, not used by the application).
- Python 3.12.10 is installed on the target laptop; Python 3.11 is not. All pinned packages support 3.12, so 3.12 is used.
- No Docker and no system-wide application installs (user instruction). All dependencies are project-local:
  `.venv/` for Python and `frontend/node_modules/` for Node.

## Test results

- Backend pytest: **40 passed** (telemetry 11, structural 13, database 8, API/E2E 8).
- Frontend vitest: **9 passed**; `tsc` type check clean; `npm run build` succeeds.
- `scripts/validate_project.py`: **17/17 numerical benchmarks PASS**; DB ~56k records/s insert, ~44 ms filtered page.
- Demo campaigns: CMP-20261213-0001 healthy → PASS 9/9; CMP-20261213-0002 degraded → FAIL (QC-06 shift 10.557 %, QC-08 CRITICAL).
- Live API smoke test: all endpoints used by the 12 pages return 200 (PDF, ZIP, CSV downloads included).
- Not done: automated in-browser UI test (3D view needs WebGL); see docs/validation.md.

- `.env.example` and `.gitignore` rewritten for SatQual (Mongo settings removed).

## Blockers

None.
