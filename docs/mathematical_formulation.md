# Mathematical formulation

Units are SI throughout (accelerations are shown in g, where g₀ = 9.80665 m/s²).

## 1. Telemetry models (Member 1)

- Thermal, first order: T[k+1] = T[k] + (Δt/τ)·(T_eq − T[k]). T_eq depends on illumination and power.
- State of charge (coulomb counting): SOC[k+1] = SOC[k] − 100·I·Δt / (3600·C_Ah).
- Battery voltage: V = V_ocv(SOC) − I·R_int.
- Measurement: y = x + ε with ε ~ N(0, σ²), where σ comes from `sensor_limits.yaml`.
- Robust z-score: z = (x − median_w) / (1.4826·MAD_w), where w is the preceding 40 samples.
- Metrics: precision = TP/(TP+FP), recall = TP/(TP+FN), F1 = 2PR/(P+R), FPR = FP/(FP+TN). A metric with a zero denominator is undefined and stored as null.

## 2. Mass properties

- Structural parts: m = ρ·V. Components: configured budget mass.
- Centre of gravity: r_cg = Σ mᵢ rᵢ / Σ mᵢ.
- Box inertia: I_xx = m(b² + c²)/12, and similarly for the other axes. Parallel axis: I = Σ [I_own + m(|d|² δ − d dᵀ)].

## 3. Stiffness and static stress

- The rail group is one section with rigid diaphragms: I = Σ (I_own + A·d²). For four square rails of side a at ±dx: I_y = 4(a⁴/12 + a²·dx²).
- Axial: k_ax = E·A_total / L. Lateral cantilever tip: k = 3EI / L³.
- Rayleigh SDOF: assumed shape ψ(ξ) = (3ξ² − ξ³)/2, generalised mass m* = Σ mᵢ ψ(zᵢ/L)² + ∫ μ ψ² dz, and f = √(k/m*)/(2π). This is an upper bound to the true first frequency.
- Static load: F = n·g₀·m_total at the CG. Base moment M = F·z_cg. Stress σ = M·c/I + F_ax/A.
- FoS = σ_yield/σ. MoS = FoS/FoS_required − 1.

## 4. Beam finite-element model

- Euler–Bernoulli beam element, length l. Bending stiffness: (EI/l³)·[[12, 6l, −12, 6l], [6l, 4l², −6l, 2l²], …]. Consistent mass: (μl/420)·[[156, 22l, 54, −13l], …].
- Each node has 6 DOF: u_x, θ_y, u_y, θ_x, u_z, φ_z. Axial and torsion use linear elements (EA/l, GJ/l).
- Component masses are lumped at nodes, distributed over their height.
- Clamped base: the DOFs of node 0 are removed. Solve K φ = ω² M φ with `scipy.linalg.eigh`, separately for each uncoupled DOF group. This avoids arbitrary mixing of the two identical X and Y bending modes.
- Mass-normalised: φᵀMφ = 1. Participation Γ_d = φᵀ M r_d. Effective mass m_eff = Γ_d².
- Checks: symmetry of K and M, M positive-definite, and exactly 6 rigid-body modes for the free (unconstrained) model.
- Benchmark: a clamped-free uniform beam has f_i = (β_i L)²/(2π L²)·√(EI/μ), with β₁L = 1.8751, β₂L = 4.6941, β₃L = 7.8548.

## 5. Base-excitation response (modal superposition)

The relative displacement at the response node for a base acceleration a_b(ω) is:

H_rel(ω) = Σ_j φ_j(node)·Γ_j·(−1) / (ω_j² − ω² + 2iζω_jω)

The absolute-acceleration transmissibility is T(ω) = 1 − ω²·H_rel(ω).

- Time domain: each modal equation q̈ + 2ζω q̇ + ω² q = −Γ a_b(t) is discretised with a first-order hold (`scipy.signal.cont2discrete`). Modes above 0.45·f_s are included quasi-statically.
- Free vibration: x(t) = e^{−ζω_n t}[x₀ cos ω_d t + ((v₀ + ζω_n x₀)/ω_d) sin ω_d t], compared with a DOP853 ODE solution. Log decrement δ = ln(x_k / x_{k+1}), giving ζ = δ/√(4π² + δ²).
- Sine sweep damping estimate: half-power bandwidth ζ ≈ (f₂ − f₁)/(2f_n).

## 6. Random vibration and signal processing

- Profile: log-log interpolation between breakpoints. RMS = √∫ G(f) df, integrated exactly per segment. Slope in dB/oct = 10·log₁₀(G₂/G₁)/log₂(f₂/f₁).
- Synthesis: random-phase multisine with A_k = √(2·G(f_k)·Δf). The signal is periodic, so the response is computed over two periods and the start-up transient discarded.
- Response PSD, analytical: G_out(f) = |T(f)|²·G_in(f). The Welch estimate of the simulated time history is compared with it.
- Miles' equation, shown for information only: G_rms ≈ √(π/2 · f_n · Q · G_in(f_n)).
- FFT amplitude: |X_k|·2/(N·CG), using a Hann window with coherent gain CG = 0.5.
- Peak value used for qualification: max(sine steady-state peak, random 3σ).

## 7. Pre/post comparison

MAC_ij = (φ_iᵀ φ_j)² / ((φ_iᵀφ_i)(φ_jᵀφ_j)). Each pre-test mode is matched to the post-test mode with the highest MAC. Frequency shift = 100·(f_post − f_pre)/f_pre.
