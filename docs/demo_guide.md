# Demo guide (about 10 minutes)

Preparation: run `scripts\setup.ps1 -DemoData` once, then `scripts\start.ps1`, and open http://127.0.0.1:5173.

| # | Page | What to show | What to say |
|---|---|---|---|
| 1 | Mission Overview | Status tiles, recent campaigns | Healthy campaign PASS, degraded FAIL. Both are computed, not preset. |
| 2 | Satellite Design | Rotate the model, use the exploded slider, click the battery, CG marker | Built from the same YAML part list used in the calculations. It is a simplified visualisation. |
| 3 | Structural Calculations | Mass tab (formula + substitution), Stress tab, change rail size to 6 mm and recalculate | Every result shows its formula and assumption. FoS is large; stiffness is the driver. |
| 4 | Modal Analysis | Mode table, click mode 1 then mode 3, benchmark table | Beam model checked against the analytical cantilever (error < 0.002 %). |
| 5 | Vibration Analysis | Sine sweep (peak at about 370 Hz), Random, then the PSD tab | The analytical and Welch PSD curves agree, which validates the time simulation. |
| 6 | Telemetry Simulator | Add a `battery_overheating` fault and generate | Faults are labelled so that detectors can be scored. |
| 7 | Health Monitoring | battery_temp with limit lines, health timeline | Raw vs cleaned data; raw is never modified. |
| 8 | Anomaly Analysis | Metrics chart and event table | Compare the three methods: threshold (precise), statistical (sensitive), Isolation Forest (multi-channel). |
| 9 | Qualification Campaign | Start a degraded campaign and watch the 27 stages; then the criteria table and comparison | QC-06 fails because stiffness loss shifts the frequency by about 10.6 %. |
| 10 | Database Explorer | raw_telemetry row count, filter by campaign, CSV export, backup | SQLite with WAL and foreign keys. Allow-listed browsing, no SQL injection surface. |
| 11 | Reports | Download the PDF | 23 sections, including assumptions and the disclaimer. |
| 12 | Methodology | Limitations list | Be clear about what the model does not include. |

Likely questions:

- *Why is the mass below the 4 kg target?* The target is a design goal. The calculated value comes from the configured parts and is never forced to the target.
- *Is this certified?* No. It is a simulated educational assessment.
