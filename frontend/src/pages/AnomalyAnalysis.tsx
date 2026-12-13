import { useCallback, useState } from "react";
import { useApi, useAction } from "../hooks/useApi";
import { useCampaign } from "../hooks/CampaignContext";
import { api, qs } from "../services/api";
import CampaignPicker from "../components/CampaignPicker";
import Plot from "../components/Plot";
import { Badge, Empty, ErrorBox, Loading, PageHeader, fmt } from "../components/ui";

const METHODS = ["threshold", "statistical", "isolation_forest"];

export default function AnomalyAnalysis() {
  const { selectedId } = useCampaign();
  const [cid, setCid] = useState<number | null>(null);
  const [method, setMethod] = useState("");
  const [severity, setSeverity] = useState("");
  const [page, setPage] = useState(1);
  const onPick = useCallback((id: number) => { setCid(id); setPage(1); }, []);

  const events = useApi<any>(cid ? `/anomalies${qs({ campaign_id: cid, method, severity, page, page_size: 25 })}` : null);
  const evals = useApi<any>(cid ? `/anomalies/evaluation?campaign_id=${cid}` : null);
  const detect = useAction<any>();

  async function rerun() {
    if (!cid) return;
    await detect.run(() => api.post("/anomalies/detect", { campaign_id: cid }));
    events.reload();
    evals.reload();
  }

  const rows: any[] = evals.data?.evaluations ?? [];
  const available = rows.filter((r) => r.available);

  return (
    <div className="space-y-4">
      <PageHeader title="Anomaly Analysis" subtitle="Threshold, rolling-statistics and Isolation Forest detectors compared against injected ground truth">
        <CampaignPicker value={cid} onChange={onPick} fallback={selectedId} />
        <button className="btn-secondary" onClick={rerun} disabled={!cid || detect.running}>{detect.running ? "Detecting..." : "Re-run detection"}</button>
      </PageHeader>
      <ErrorBox message={detect.error} />

      <div className="card">
        <div className="card-title">Detection performance (per sample and per event)</div>
        {evals.loading && <Loading />}
        <ErrorBox message={evals.error} />
        {rows.length === 0 && !evals.loading && <Empty>No evaluation stored for this campaign.</Empty>}
        {available.length > 0 && (
          <Plot height={280} data={["precision", "recall", "f1"].map((k) => ({
            type: "bar", name: k, x: available.map((r) => `${r.phase} / ${r.method}`), y: available.map((r) => r[k]),
          }))} layout={{ barmode: "group", yaxis: { range: [0, 1], title: "score" } }} />
        )}
        {rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>Phase</th><th>Method</th><th>TP</th><th>FP</th><th>TN</th><th>FN</th><th>Precision</th><th>Recall</th><th>F1</th><th>FPR</th><th>Events found</th><th>Mean delay [s]</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{r.phase}</td><td>{r.method}</td>
                    {r.available ? (
                      <>
                        <td className="mono">{r.tp}</td><td className="mono">{r.fp}</td><td className="mono">{r.tn}</td><td className="mono">{r.fn}</td>
                        <td className="mono">{fmt(r.precision, 3)}</td><td className="mono">{fmt(r.recall, 3)}</td><td className="mono">{fmt(r.f1, 3)}</td>
                        <td className="mono">{fmt(r.false_positive_rate, 3)}</td>
                        <td className="mono">{r.detected_events ?? "—"} / {r.truth_events ?? "—"}</td><td className="mono">{fmt(r.mean_delay_s, 3)}</td>
                      </>
                    ) : (
                      <td colSpan={10} className="text-slate-400">{r.note ?? "Not available (no ground truth)"}</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-2 text-xs text-slate-500">“—” means the metric is undefined (e.g. no positive samples), not zero. Ground truth exists only for simulated faults.</p>
      </div>

      <div className="card">
        <div className="mb-2 flex flex-wrap items-end gap-3">
          <div className="card-title mb-0">Anomaly events</div>
          <select className="input" aria-label="Method" value={method} onChange={(e) => { setMethod(e.target.value); setPage(1); }}>
            <option value="">all methods</option>{METHODS.map((m) => <option key={m}>{m}</option>)}
          </select>
          <select className="input" aria-label="Severity" value={severity} onChange={(e) => { setSeverity(e.target.value); setPage(1); }}>
            <option value="">all severities</option><option>WARNING</option><option>CRITICAL</option>
          </select>
          {events.data && <span className="text-xs text-slate-500">{events.data.total} events · {events.data.query_ms} ms</span>}
        </div>
        {events.loading && <Loading />}
        <ErrorBox message={events.error} />
        {events.data && events.data.records.length === 0 && <Empty>No events match.</Empty>}
        {events.data && events.data.records.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>Phase</th><th>Method</th><th>Sensor</th><th>Severity</th><th>Samples</th><th>Duration [s]</th><th>Observed</th><th>Expected</th><th>Explanation</th></tr></thead>
              <tbody>
                {events.data.records.map((e: any) => (
                  <tr key={e.id}>
                    <td>{e.phase}</td><td>{e.method}</td><td>{e.sensor_id ?? "multi-channel"}</td><td><Badge value={e.severity} /></td>
                    <td className="mono">{e.start_index}–{e.end_index}</td><td className="mono">{fmt(e.duration_s, 4)}</td>
                    <td className="mono">{fmt(e.observed_value)}</td><td className="mono text-xs">{e.expected_range}</td>
                    <td className="text-xs text-slate-400">{e.explanation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-2 flex items-center gap-2 text-sm">
              <button className="btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <span>Page {events.data.page} / {Math.max(events.data.pages, 1)}</span>
              <button className="btn-secondary" disabled={page >= events.data.pages} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
