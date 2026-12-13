# Member 3 — Structural and vibration analysis

Code: `backend/app/structural/`. Configuration: `configs/satellite.yaml`, `configs/qualification_profile.yaml`. Equations: [mathematical_formulation.md](mathematical_formulation.md).

| File | Purpose |
|---|---|
| `geometry.py` | Builds the part list (4 rails, end plates, internal plates, components) from the YAML. Checks envelope fit and overlaps. |
| `mass_properties.py` | Mass budget, CG, and inertia tensor (box parts, parallel-axis theorem). |
| `stiffness.py` | Rail-group section properties; axial and tip stiffness; Rayleigh SDOF frequencies. |
| `stress_analysis.py` | Equivalent static loads (10 g), bending and axial stress, FoS, MoS, displacements. |
| `modal_analysis.py` | Beam FE model (30 elements, 6 DOF per node), eigen-solution, effective mass, checks, cantilever benchmark, MAC matching. |
| `dynamic_response.py` | Base-excitation response by modal superposition (frequency and time domain). |
| `free_vibration.py`, `sine_sweep.py`, `random_vibration.py` | The three simulated tests. |
| `signal_processing.py` | RMS, FFT (Hann, amplitude corrected), Welch PSD, peak finding and classification. |
| `qualification.py` | Evaluates criteria QC-01 to QC-09 to PASS / FAIL / INCONCLUSIVE. |

## Reference design results

| Quantity | Value |
|---|---|
| Total mass | 3.3145 kg (structure 0.398 kg); CG z = 148.1 mm |
| Axial stiffness / tip stiffness | 6.65·10⁷ N/m / 4.65·10⁶ N/m |
| Static stress (10 g) / FoS | 5.09 MPa / 54.2 |
| Modes | 371.0 Hz bending X and Y; 1113.9 Hz torsion; 1115.6 Hz axial; 2410 Hz 2nd bending |
| Rayleigh SDOF lateral | 414.5 Hz (+11.7 %, an expected upper bound) |
| Sine sweep peak | \|T\| = 15.8 at 370.4 Hz; damping estimated 0.0301 (input 0.03) |
| Random | input 7.356 g RMS; response 18.5 g RMS (analytical 18.6); 3σ 55.6 g |

The large FoS is realistic for a CubeSat frame under quasi-static loads. Stiffness (frequency), not strength, is the driving requirement.

## What the model does NOT include

Joint and fastener flexibility, plate and panel modes, stress concentrations, shear deformation, and the real dispenser boundary conditions (rails guided, not base clamped). This is why the results are labelled "reduced-order model" throughout the UI and report.

## Degraded scenario

Post-test stiffness is multiplied by 0.80 and damping set to 0.04 (`qualification_profile.yaml`). In theory f scales with √0.8, giving a shift of about −10.6 %. The campaign computes this independently, and criterion QC-06 (≤ 5 %) fails as a consequence, not because it was preset.
