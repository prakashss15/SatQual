# Architecture

```mermaid
flowchart LR
  UI["React app (Vite, :5173)<br/>12 pages, Plotly, Three.js"] -- "/api (proxy)" --> API["Flask REST API (:5000)<br/>blueprints"]
  API --> TEL["Member 1<br/>telemetry/"]
  API --> STR["Member 3<br/>structural/"]
  API --> CMP["Campaign engine<br/>services/campaign_service.py"]
  CMP --> TEL
  CMP --> STR
  CMP --> REP["reports/<br/>graphs + PDF"]
  TEL --> DB[("SQLite<br/>data/satqual.db")]
  CMP --> DB
  API --> ARC["Member 2<br/>database/"] --> DB
  CMP --> FILES["datasets/ results/<br/>CSV, NPZ, PNG, PDF"]
  CFG["configs/*.yaml"] --> TEL
  CFG --> STR
```

## Request flow

1. The browser calls `/api/...`. In development, Vite forwards the request to Flask on port 5000.
2. Blueprints in `backend/app/api/` validate the input with pydantic. Each one returns either `{"ok": true, "data": ...}` or `{"ok": false, "error": "...", "details": [...]}` with a matching HTTP status.
3. Calculations live in plain Python modules (`telemetry/`, `structural/`) that do not depend on Flask, so they can be tested directly.
4. Long work, a full campaign, runs in a small background thread pool (`services/simulation_manager.py`, one job by default). The UI polls `/api/campaigns/<id>/status`.

## Campaign stages (27)

```mermaid
flowchart TD
  A["1-3 create, load configs, snapshot"] --> B["4-8 pre-test telemetry: generate, archive, preprocess, detect, evaluate"]
  B --> C["9-13 geometry, mass, stiffness, stress, modal (pre)"]
  C --> D["14-17 free vibration, sine sweep, random vibration, FFT/PSD"]
  D --> E["18-19 degradation (degraded scenario only), post-test modal + sine"]
  E --> F["20-23 post-test telemetry: generate, preprocess, detect, evaluate"]
  F --> G["24-25 pre/post comparison (MAC), qualification criteria"]
  G --> H["26-27 datasets + graphs, PDF report"]
```

Each stage is recorded in `campaign_stages` with its status and duration. If the server restarts, campaigns left `RUNNING` are marked `INTERRUPTED`, and nothing is silently lost.

## Key design decisions

| Decision | Reason |
|---|---|
| SQLite + WAL | No server to install. WAL lets the UI read while a campaign writes. |
| Alembic migrations | Schema changes are versioned and repeatable. |
| Config in YAML | Every assumption is in one visible place and is copied (snapshot) into each campaign. |
| Raw data never modified | Preprocessing writes to a separate table, so the original stays traceable. |
| Outcome never forced | The degraded scenario changes inputs (stiffness ×0.8, faults). PASS/FAIL comes from the computed numbers. |
| Files referenced via `report_metadata` | Downloads look up a stored path and checksum and never use a client-supplied path. |
