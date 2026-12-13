import { useEffect, useState, type FormEvent } from "react";
import { api } from "../services/api";
import { useAction, useApi } from "../hooks/useApi";
import { useCampaign } from "../hooks/CampaignContext";
import { Badge, Empty, ErrorBox, Loading, PageHeader, fmt } from "../components/ui";
import type { Campaign, Criterion, Stage } from "../types";

const DISCLAIMER = "Simulated qualification assessment for education only. Not a flight certification or a launch-provider approval.";

export default function QualificationCampaign() {
  const { selectedId, select, refresh } = useCampaign();
  const [name, setName] = useState("Qualification campaign");
  const [scenario, setScenario] = useState("healthy");
  const [seed, setSeed] = useState(42);
  const start = useAction<Campaign>();
  const [status, setStatus] = useState<(Campaign & { stages: Stage[] }) | null>(null);

  // Poll the selected campaign's status every 1.5 s while it is running.
  useEffect(() => {
    if (!selectedId) return;
    let stop = false;
    let timer: number | undefined;
    async function poll() {
      try {
        const s = await api.get<Campaign & { stages: Stage[] }>(`/campaigns/${selectedId}/status`);
        if (stop) return;
        setStatus(s);
        if (s.status === "RUNNING" || s.status === "PENDING") timer = window.setTimeout(poll, 1500);
        else refresh();
      } catch {
        /* shown by results loader */
      }
    }
    poll();
    return () => { stop = true; window.clearTimeout(timer); };
  }, [selectedId]); // eslint-disable-line react-hooks/exhaustive-deps

  const done = status?.status === "COMPLETED";
  const results = useApi<any>(done ? `/campaigns/${selectedId}/results` : null);
  const compare = useApi<any[]>(`/campaigns/compare${done ? `?_=${selectedId}` : ""}`);

  async function onStart(e: FormEvent) {
    e.preventDefault();
    const c = await start.run(() => api.post<Campaign>("/campaigns", { name, scenario, seed }));
    if (c) {
      await refresh();
      select(c.id);
    }
  }

  const criteria: Criterion[] = results.data?.qualification ?? [];

  return (
    <div className="space-y-4">
      <PageHeader title="Qualification Campaign" subtitle="27-stage campaign: telemetry → structure → vibration → telemetry → comparison → assessment → report" />
      <div className="grid gap-4 lg:grid-cols-3">
        <form className="card space-y-3" onSubmit={onStart}>
          <div className="card-title">Start a new campaign</div>
          <label className="label">Name<input className="input w-full" value={name} onChange={(e) => setName(e.target.value)} required /></label>
          <label className="label">Scenario
            <select className="input w-full" value={scenario} onChange={(e) => setScenario(e.target.value)}>
              <option value="healthy">healthy — no damage, no post-test faults</option>
              <option value="degraded">degraded — 20 % stiffness loss + post-test faults</option>
            </select>
          </label>
          <label className="label">Seed<input className="input w-full" type="number" min={0} value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></label>
          <ErrorBox message={start.error} />
          <button className="btn" disabled={start.running}>{start.running ? "Starting..." : "Start campaign"}</button>
          <p className="text-xs text-slate-500">Runs in the background (~15 s). The outcome is computed, never preset: the degraded scenario only changes the inputs.</p>
        </form>

        <div className="card lg:col-span-2">
          <div className="card-title">Progress {status && <>— {status.code} <Badge value={status.status} /></>}</div>
          {!status && <Empty>Select or start a campaign.</Empty>}
          {status && (
            <>
              <div className="mb-3 h-2 w-full overflow-hidden rounded bg-slate-800">
                <div className="h-full bg-cyan-500 transition-all" style={{ width: `${status.progress_pct}%` }} />
              </div>
              {status.error_message && <ErrorBox message={status.error_message} />}
              <div className="grid max-h-72 grid-cols-1 gap-x-4 overflow-y-auto text-sm md:grid-cols-2">
                {status.stages.map((s) => (
                  <div key={s.stage_index} className="flex items-center justify-between border-b border-slate-800 py-1">
                    <span className="text-slate-300">{s.stage_index}. {s.name}</span>
                    <span className="flex items-center gap-2">
                      {s.duration_s !== null && <span className="mono text-xs text-slate-500">{fmt(s.duration_s, 3)} s</span>}
                      <Badge value={s.status} />
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>

      {done && (
        <div className="card">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="card-title mb-0">Simulated Qualification Assessment — overall <Badge value={status?.qualification_status} /></div>
          </div>
          <p className="mb-3 rounded border border-amber-700 bg-amber-950/40 p-2 text-xs text-amber-200">{DISCLAIMER}</p>
          {results.loading && <Loading />}
          <ErrorBox message={results.error} />
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>ID</th><th>Criterion</th><th>Value</th><th>Limit</th><th>Status</th><th>Explanation</th></tr></thead>
              <tbody>
                {criteria.map((c) => (
                  <tr key={c.criterion_id}>
                    <td className="mono">{c.criterion_id}</td><td>{c.description}</td>
                    <td className="mono">{typeof c.value === "number" ? fmt(c.value, 5) : String(c.value ?? "—")} {c.unit}</td>
                    <td className="mono">{c.limit}</td><td><Badge value={c.status} /></td>
                    <td className="text-xs text-slate-400">{c.explanation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-title">Campaign comparison (latest completed)</div>
        <ErrorBox message={compare.error} />
        {compare.data && compare.data.length === 0 && <Empty>No completed campaigns yet.</Empty>}
        {compare.data && compare.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>Campaign</th><th>Scenario</th><th>f₁ pre [Hz]</th><th>f₁ post [Hz]</th><th>Max shift [%]</th><th>Random RMS [g]</th><th>Health before → after</th><th>Events</th><th>Result</th></tr></thead>
              <tbody>
                {compare.data.map((c) => (
                  <tr key={c.id} className="cursor-pointer hover:bg-navy-800" onClick={() => select(c.id)}>
                    <td className="mono">{c.code}</td><td>{c.scenario}</td>
                    <td className="mono">{fmt(c.first_frequency_pre_hz, 5)}</td><td className="mono">{fmt(c.first_frequency_post_hz, 5)}</td>
                    <td className="mono">{fmt(c.max_abs_frequency_shift_pct, 4)}</td><td className="mono">{fmt(c.random_response_rms_g, 4)}</td>
                    <td><Badge value={c.initial_functional_status} /> → <Badge value={c.final_functional_status} /></td>
                    <td className="mono">{c.anomaly_events}</td><td><Badge value={c.qualification_status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
