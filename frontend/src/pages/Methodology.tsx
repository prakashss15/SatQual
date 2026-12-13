import { useApi } from "../hooks/useApi";
import { PageHeader } from "../components/ui";

// Plain-language summary of the methods. Full derivations: docs/mathematical_formulation.md
const SECTIONS: { title: string; items: string[] }[] = [
  {
    title: "Member 1 — Telemetry and anomaly detection",
    items: [
      "Synthetic telemetry: first-order thermal models, battery charge counting (SOC), voltage = open-circuit voltage − I·R, solar input during illumination, accelerometers read +1 g on Z on the ground and 0 g in orbit. Gaussian sensor noise is added.",
      "Fault injection (physical faults such as overheating or battery drain, and sensor faults such as spikes, stuck values, drift and dropouts) with ground-truth labels for every injected fault.",
      "Preprocessing: timestamp checks, sorting, duplicate removal, invalid values set to missing, short-gap interpolation. Raw data is stored unchanged; cleaned data is stored separately.",
      "Detector 1 — threshold limits with persistence (3 samples) and hysteresis.",
      "Detector 2 — robust rolling z-score (median / MAD of the preceding 40 samples).",
      "Detector 3 — Isolation Forest (scikit-learn) trained on a separate healthy reference run, never on the data being tested.",
      "Evaluation against ground truth: per-sample confusion matrix (precision, recall, F1, false-positive rate) and per-event detection with detection delay. Undefined metrics are shown as “—”.",
    ],
  },
  {
    title: "Member 2 — Archive database",
    items: [
      "SQLite with foreign keys ON, WAL journal mode and a busy timeout; schema managed with Alembic migrations (Flask-Migrate).",
      "18 tables: satellites, campaigns and stages, sensor definitions, telemetry batches, raw / processed telemetry, health samples, ground truth, anomaly events and evaluations, structural models and calculations, modal results, vibration runs and samples, qualification results and report metadata.",
      "Duplicate ingestion is blocked by a checksum per batch. Large vibration time histories are stored as compressed NPZ files with a SHA-256 checksum; small ones as rows.",
      "The explorer only browses an allow-list of tables with parameterised filters; there is no free-form SQL.",
    ],
  },
  {
    title: "Member 3 — Structure and vibration",
    items: [
      "Mass budget from geometry (density × volume for structure, configured values for components), centre of gravity and inertia tensor (parallel-axis theorem).",
      "Stiffness of the four-rail group treated as one composite beam; Rayleigh single-degree-of-freedom frequency estimates; equivalent static stress, factor of safety and margin of safety.",
      "Modal analysis: Euler–Bernoulli beam finite elements (30 elements, 6 DOF per node) with lumped component masses and a clamped base; generalised eigenproblem K φ = ω² M φ. Checked against the analytical cantilever solution.",
      "Free vibration: ODE solution compared with the analytical damped response; damping recovered by logarithmic decrement.",
      "Sine sweep: steady-state transmissibility from modal superposition plus a time-domain chirp check.",
      "Random vibration: input synthesised from the PSD profile, response by modal superposition in the time domain, verified with Welch PSD and the analytical |T|²·PSD result. FFT peaks are compared with modal frequencies.",
      "Pre/post comparison: modes matched by MAC; frequency shift in %. The degraded scenario reduces stiffness by 20 % (an input, not a forced result).",
    ],
  },
  {
    title: "Qualification assessment",
    items: [
      "Nine criteria (QC-01…QC-09) from configs/qualification_profile.yaml: first frequency, displacement, acceleration, stress, factor of safety, frequency shift, initial and final functional health, and evidence completeness.",
      "Each criterion is PASS, FAIL or INCONCLUSIVE (missing data). Overall result is FAIL if any criterion fails.",
      "This is a simulated, educational assessment. It is not a certification and does not represent any launch provider's requirements.",
    ],
  },
];

export default function Methodology() {
  const schema = useApi<{ mermaid: string }>("/database/schema");
  return (
    <div className="space-y-4">
      <PageHeader title="Methodology" subtitle="How the numbers are produced, and what is assumed. Details: docs/ folder." />
      {SECTIONS.map((s) => (
        <div key={s.title} className="card">
          <div className="card-title">{s.title}</div>
          <ul className="list-disc space-y-1 pl-6 text-sm text-slate-300">{s.items.map((i) => <li key={i}>{i}</li>)}</ul>
        </div>
      ))}
      <div className="card">
        <div className="card-title">Main limitations</div>
        <ul className="list-disc space-y-1 pl-6 text-sm text-slate-300">
          <li>All telemetry is synthetic (or user-uploaded); there is no real flight or test data.</li>
          <li>The structure is a reduced-order beam model, not a validated 3D finite-element model; joints, panels and local modes are not modelled.</li>
          <li>Limits, damping, loads and component masses are educational assumptions from the YAML configuration files.</li>
        </ul>
      </div>
      {schema.data && (
        <div className="card">
          <div className="card-title">Database schema (Mermaid ER text, generated from the models)</div>
          <pre className="mono max-h-80 overflow-auto text-xs text-slate-400">{schema.data.mermaid}</pre>
        </div>
      )}
    </div>
  );
}
