# Validation and test results

All numbers below were produced by running the code. Re-run the checks with:

```powershell
cd backend;  ..\.venv\Scripts\python.exe -m pytest
cd frontend; npm test
.venv\Scripts\python.exe scripts\validate_project.py
```

## Numerical benchmarks (`scripts/validate_project.py`)

Full table: `results/validation/validation_report.md` (and `.json`). **17 / 17 passed.**

| Benchmark | Expected | Computed | Rel. error |
|---|---|---|---|
| Box mass ρV | 0.27 kg | 0.27 | 2e-16 |
| CG of two masses | 2 m | 2 | 0 |
| Cantilever stiffness 3EI/L³ | 4.65087e6 N/m | 4.65087e6 | 0 |
| SDOF frequency | 100.658 Hz | 100.658 | 0 |
| SDOF FFT peak | 100.638 Hz | 101 | 3.6e-3 (FFT bin resolution) |
| Free vibration: ODE vs analytical | — | max diff 1.7e-10·x₀ | — |
| Log-decrement damping | 0.02 | 0.02 | 2e-6 |
| Cantilever modes 1/2/3 (20 elements) | 55.959 / 350.69 / 981.94 Hz | 55.959 / 350.69 / 981.96 | 5e-8 / 2e-6 / 1.6e-5 |
| FFT peak and amplitude | 125 Hz, 3.0 | 125, 3.0 | 0, 1.5e-10 |
| Sine RMS | 2.12132 | 2.12132 | 2e-16 |
| Welch PSD integral vs variance | 3.98722 | 3.98374 | 8.7e-4 |
| Random input RMS | 7.356 g | 7.35617 g | 2.3e-5 |
| Response RMS: time domain vs analytical | 18.609 g | 18.525 g | 4.5e-3 |
| Frequency shift for k×0.81 | −10 % | −10 % | 1e-10 |

Informative: Rayleigh SDOF 414.5 Hz vs beam FE 371.0 Hz (+11.7 %, consistent with Rayleigh being an upper bound).

## Automated tests

| Suite | Tests | Result |
|---|---|---|
| Backend pytest (`backend/tests/`): telemetry 11, structural 13, database 8, API / end-to-end 8 | 40 | 40 passed (about 30 s) |
| Frontend vitest (`frontend/src/tests/`): form validation, API wrapper errors, loading/error states, plot rendering, download links | 9 | 9 passed |
| Frontend type check and production build (`npm run build`) | — | succeeded |

The backend end-to-end tests run complete healthy and degraded campaigns in a temporary database. They also check that a campaign runs in the background.

## End-to-end campaigns (stored demo database)

| Campaign | Scenario | Result | Notes |
|---|---|---|---|
| CMP-20261213-0001 | healthy | PASS (9/9) | |
| CMP-20261213-0002 | degraded | FAIL | QC-06 frequency shift 10.557 % > 5 %; QC-08 final health CRITICAL; the other 7 pass |

## API smoke test

With the backend running, every endpoint used by the 12 pages returned HTTP 200. This includes the PDF report (0.74 MB), the ZIP export (6.0 MB) and CSV export. Invalid input returned 422 with a clear message.

## Not verified

- The UI has not been tested in a real browser by an automated browser test. The 3D view needs WebGL, and the component tests mock Plotly.
- No comparison against physical test data. None exists for this educational design.
