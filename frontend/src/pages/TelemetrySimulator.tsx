import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Plus, Trash2, Upload } from "lucide-react";
import { api } from "../services/api";
import { useApi, useAction } from "../hooks/useApi";
import { Badge, ErrorBox, KeyValues, PageHeader, fmt } from "../components/ui";

interface FaultRow { fault_type: string; sensor: string; start_index: number; duration_samples: number; severity: "warning" | "critical" }

/** Check the form before sending it (the backend validates again). Returns a list of problems. */
export function validateTelemetryForm(n: number, seed: number, faults: FaultRow[]): string[] {
  const errs: string[] = [];
  if (!Number.isInteger(n) || n < 100 || n > 50000) errs.push("Number of samples must be an integer between 100 and 50000.");
  if (!Number.isInteger(seed) || seed < 0) errs.push("Seed must be a non-negative integer.");
  faults.forEach((f, i) => {
    if (f.start_index < 0 || f.start_index >= n) errs.push(`Fault ${i + 1}: start index must be between 0 and ${n - 1}.`);
    if (f.duration_samples < 1) errs.push(`Fault ${i + 1}: duration must be at least 1 sample.`);
  });
  return errs;
}

export default function TelemetrySimulator() {
  const types = useApi<{ fault_type: string; default_sensor: string | null }[]>("/telemetry/fault-types");
  const [name, setName] = useState("Telemetry simulation");
  const [n, setN] = useState(5000);
  const [seed, setSeed] = useState(42);
  const [scenario, setScenario] = useState("ground");
  const [faults, setFaults] = useState<FaultRow[]>([]);
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const gen = useAction<any>();
  const up = useAction<any>();
  const [file, setFile] = useState<File | null>(null);

  function addFault() {
    setFaults([...faults, { fault_type: "battery_overheating", sensor: "", start_index: Math.floor(n / 3), duration_samples: 300, severity: "critical" }]);
  }
  function setFault(i: number, patch: Partial<FaultRow>) {
    setFaults(faults.map((f, j) => (j === i ? { ...f, ...patch } : f)));
  }

  async function onGenerate(e: FormEvent) {
    e.preventDefault();
    const errs = validateTelemetryForm(n, seed, faults);
    setFormErrors(errs);
    if (errs.length) return;
    await gen.run(() => api.post("/telemetry/generate", {
      name, n_samples: n, seed, scenario,
      faults: faults.map((f) => ({ ...f, sensor: f.sensor || null })),
    }));
  }

  async function onUpload(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    form.append("scenario", scenario);
    await up.run(() => api.upload("/telemetry/upload", form));
  }

  const result = gen.result ?? up.result;

  return (
    <div className="space-y-4">
      <PageHeader title="Telemetry Simulator" subtitle="Member 1 — generate synthetic health telemetry with injected faults, or upload a CSV" />
      <div className="grid gap-4 lg:grid-cols-2">
        <form className="card space-y-3" onSubmit={onGenerate} noValidate>
          <div className="card-title">Generate synthetic telemetry</div>
          <div className="grid grid-cols-2 gap-3">
            <label className="label">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>
            <label className="label">Scenario
              <select className="input" value={scenario} onChange={(e) => setScenario(e.target.value)}>
                <option value="ground">ground (1 g on Z)</option><option value="orbit">orbit (0 g)</option>
              </select>
            </label>
            <label className="label">Samples (1 s each)<input className="input" type="number" value={n} onChange={(e) => setN(Number(e.target.value))} /></label>
            <label className="label">Random seed<input className="input" type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></label>
          </div>
          <div>
            <div className="mb-1 flex items-center justify-between text-sm text-slate-300">
              Injected faults ({faults.length})
              <button type="button" className="btn-secondary" onClick={addFault}><Plus className="h-4 w-4" /> Add fault</button>
            </div>
            {faults.map((f, i) => (
              <div key={i} className="mb-2 grid grid-cols-6 items-end gap-2">
                <label className="label col-span-2">Type
                  <select className="input" value={f.fault_type} onChange={(e) => setFault(i, { fault_type: e.target.value })}>
                    {(types.data ?? []).map((t) => <option key={t.fault_type}>{t.fault_type}</option>)}
                  </select>
                </label>
                <label className="label">Start<input className="input" type="number" value={f.start_index} onChange={(e) => setFault(i, { start_index: Number(e.target.value) })} /></label>
                <label className="label">Length<input className="input" type="number" value={f.duration_samples} onChange={(e) => setFault(i, { duration_samples: Number(e.target.value) })} /></label>
                <label className="label">Severity
                  <select className="input" value={f.severity} onChange={(e) => setFault(i, { severity: e.target.value as FaultRow["severity"] })}>
                    <option>critical</option><option>warning</option>
                  </select>
                </label>
                <button type="button" className="btn-secondary" aria-label="Remove fault" onClick={() => setFaults(faults.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button>
              </div>
            ))}
            <p className="text-xs text-slate-500">Sensor defaults to the fault type's typical sensor. Faults are labelled as ground truth for evaluation.</p>
          </div>
          {formErrors.length > 0 && <ErrorBox message={formErrors.join(" ")} />}
          <ErrorBox message={gen.error} />
          <button className="btn" disabled={gen.running}>{gen.running ? "Generating and analysing..." : "Generate and analyse"}</button>
        </form>

        <form className="card space-y-3" onSubmit={onUpload}>
          <div className="card-title">Upload telemetry CSV</div>
          <p className="text-sm text-slate-400">
            Required: a <span className="mono">timestamp</span> column (ISO-8601 UTC) and at least one sensor column
            (<span className="mono">obc_temp, battery_temp, payload_temp, battery_voltage, battery_current, battery_soc,
            solar_voltage, solar_current, accel_x, accel_y, accel_z</span>). Max 100 000 rows. Uploaded data has no ground
            truth, so evaluation metrics are not available.
          </p>
          <input type="file" accept=".csv" aria-label="CSV file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-sm" />
          <ErrorBox message={up.error} />
          <button className="btn" disabled={!file || up.running}><Upload className="h-4 w-4" /> {up.running ? "Uploading..." : "Upload and analyse"}</button>
        </form>
      </div>

      {result && (
        <div className="card space-y-3">
          <div className="card-title">Result — campaign {result.campaign.code}</div>
          <div className="flex flex-wrap gap-6 text-sm">
            <div>Samples: <span className="mono">{result.samples}</span></div>
            <div>Anomaly events: <span className="mono">{result.analysis?.anomaly_events}</span></div>
            <div>Functional status: <Badge value={result.analysis?.functional?.status} /></div>
            {result.truth_fraction !== undefined && <div>Fault-affected samples (truth): <span className="mono">{fmt(100 * result.truth_fraction, 3)} %</span></div>}
          </div>
          {result.note && <p className="text-xs text-amber-300">{result.note}</p>}
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <div className="mb-1 text-sm text-slate-300">Preprocessing log (raw data is never modified)</div>
              <table className="table">
                <thead><tr><th>Step</th><th>Sensor</th><th>Action</th><th>Count</th></tr></thead>
                <tbody>
                  {(result.analysis?.preprocessing_log ?? []).map((r: any, i: number) => (
                    <tr key={i}><td>{r.step}</td><td>{r.sensor ?? "all"}</td><td>{r.action}</td><td className="mono">{r.count}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <div className="mb-1 text-sm text-slate-300">Samples per health state</div>
              <KeyValues obj={result.analysis?.functional?.counts} />
            </div>
          </div>
          <Link className="btn-secondary inline-flex" to={`/health?campaign=${result.campaign.id}`}>View in Health Monitoring →</Link>
        </div>
      )}
    </div>
  );
}
