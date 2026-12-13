import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useApi } from "../hooks/useApi";
import { useCampaign } from "../hooks/CampaignContext";
import { qs } from "../services/api";
import CampaignPicker from "../components/CampaignPicker";
import Plot from "../components/Plot";
import { Badge, Empty, ErrorBox, Loading, PageHeader, fmt } from "../components/ui";

const SENSORS = ["obc_temp", "battery_temp", "payload_temp", "battery_voltage", "battery_current", "battery_soc",
  "solar_voltage", "solar_current", "accel_x", "accel_y", "accel_z"];
const STATE_LEVEL: Record<string, number> = { NORMAL: 0, WARNING: 1, CRITICAL: 2, UNKNOWN: -1 };

export default function HealthMonitoring() {
  const [params] = useSearchParams();
  const { selectedId } = useCampaign();
  const [cid, setCid] = useState<number | null>(params.get("campaign") ? Number(params.get("campaign")) : null);
  const [phase, setPhase] = useState("");
  const [sensor, setSensor] = useState("battery_temp");
  const onPick = useCallback((id: number) => { setCid(id); setPhase(""); }, []);

  const tele = useApi<any>(cid ? `/telemetry${qs({ campaign_id: cid, phase, sensors: sensor, max_points: 2500 })}` : null);
  const stats = useApi<any>(cid && tele.data ? `/telemetry/statistics${qs({ campaign_id: cid, phase: tele.data.phase })}` : null);
  const d = tele.data;
  const s = d?.sensors?.[sensor];

  return (
    <div className="space-y-4">
      <PageHeader title="Health Monitoring" subtitle="Raw vs cleaned telemetry, moving average, configured limits and per-sample health state">
        <CampaignPicker value={cid} onChange={onPick} fallback={selectedId} />
      </PageHeader>
      <div className="card flex flex-wrap items-end gap-3">
        <label className="label">Phase
          <select className="input" value={d?.phase ?? phase} onChange={(e) => setPhase(e.target.value)}>
            {(d?.phases ?? []).map((p: string) => <option key={p}>{p}</option>)}
          </select>
        </label>
        <label className="label">Sensor
          <select className="input" value={sensor} onChange={(e) => setSensor(e.target.value)}>
            {SENSORS.map((x) => <option key={x}>{x}</option>)}
          </select>
        </label>
        {d && <span className="text-xs text-slate-500">{d.n_returned} of {d.n_total} samples shown (downsampled for plotting)</span>}
      </div>

      {!cid && <Empty>No completed campaign with telemetry yet.</Empty>}
      {tele.loading && <Loading />}
      <ErrorBox message={tele.error} />

      {d && s && (
        <>
          <div className="card">
            <div className="card-title">{s.limits.name} [{s.limits.unit}]</div>
            <Plot
              height={360}
              data={[
                { x: d.timestamps, y: s.raw, name: "raw", type: "scatter", mode: "lines", line: { width: 1, color: "#64748b" } },
                { x: d.timestamps, y: s.clean, name: "cleaned", type: "scatter", mode: "lines", line: { width: 1, color: "#22d3ee" } },
                { x: d.timestamps, y: s.ma, name: "moving average", type: "scatter", mode: "lines", line: { width: 2, color: "#f8fafc" } },
              ]}
              layout={{
                shapes: (["warning_min", "warning_max", "critical_min", "critical_max"] as const).map((k) => ({
                  type: "line", xref: "paper", x0: 0, x1: 1, y0: s.limits[k], y1: s.limits[k],
                  line: { dash: "dash", width: 1, color: k.startsWith("critical") ? "#ef4444" : "#f59e0b" },
                })),
                yaxis: { title: s.limits.unit },
              }}
            />
            <p className="text-xs text-slate-500">Dashed lines: amber = warning limits, red = critical limits (educational assumptions, configs/sensor_limits.yaml).</p>
          </div>
          <div className="card">
            <div className="card-title">Overall health state per sample (0 = NORMAL, 1 = WARNING, 2 = CRITICAL, −1 = UNKNOWN)</div>
            <Plot height={200} data={[{ x: d.timestamps, y: d.health.map((h: string) => STATE_LEVEL[h] ?? null), type: "scatter",
              mode: "lines", line: { shape: "hv", color: "#f59e0b" }, name: "health" }]}
              layout={{ yaxis: { tickvals: [-1, 0, 1, 2], ticktext: ["UNK", "NORMAL", "WARN", "CRIT"] } }} />
          </div>
        </>
      )}

      {stats.data && (
        <div className="card">
          <div className="card-title">Sensor statistics from the database ({stats.data.query_ms} ms query, phase {stats.data.phase})</div>
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>Sensor</th><th>Unit</th><th>Records</th><th>Missing</th><th>Min</th><th>Max</th><th>Mean</th><th>Std</th><th>RMS</th></tr></thead>
              <tbody>
                {stats.data.sensors.map((r: any) => (
                  <tr key={r.sensor_id}>
                    <td>{r.sensor_id}</td><td>{r.unit}</td><td className="mono">{r.records}</td><td className="mono">{r.missing}</td>
                    <td className="mono">{fmt(r.min)}</td><td className="mono">{fmt(r.max)}</td><td className="mono">{fmt(r.mean)}</td>
                    <td className="mono">{fmt(r.std)}</td><td className="mono">{fmt(r.rms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {d && <div className="text-sm text-slate-400">Latest sample state: <Badge value={d.health.filter(Boolean).at(-1)} /></div>}
    </div>
  );
}
