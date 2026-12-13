import { useNavigate } from "react-router-dom";
import { Play } from "lucide-react";
import { useApi, useAction } from "../hooks/useApi";
import { api } from "../services/api";
import { useCampaign } from "../hooks/CampaignContext";
import Plot from "../components/Plot";
import { Badge, Empty, ErrorBox, Loading, PageHeader, Stat, fmt } from "../components/ui";
import type { Campaign } from "../types";

export default function Overview() {
  const { data, error, loading } = useApi<any>("/overview");
  const { refresh, select } = useCampaign();
  const start = useAction<Campaign>();
  const nav = useNavigate();

  async function quickRun(scenario: "healthy" | "degraded") {
    const c = await start.run(() => api.post<Campaign>("/campaigns", { name: `Quick ${scenario} campaign`, scenario }));
    if (c) {
      await refresh();
      select(c.id);
      nav("/campaign");
    }
  }

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} />;
  const d = data;
  const tele = d.telemetry;

  return (
    <div className="space-y-4">
      <PageHeader title="Mission Overview" subtitle="Satellite identity, latest results and quick simulation controls">
        <button className="btn" onClick={() => quickRun("healthy")} disabled={start.running}>
          <Play className="h-4 w-4" /> Run healthy campaign
        </button>
        <button className="btn-secondary" onClick={() => quickRun("degraded")} disabled={start.running}>
          <Play className="h-4 w-4" /> Run degraded campaign
        </button>
      </PageHeader>
      <ErrorBox message={start.error} />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Satellite" value={d.satellite?.id} hint={`${d.satellite?.name ?? ""} · ${d.satellite?.type ?? ""}`} />
        <Stat label="Health status (latest)" value={<Badge value={d.health_status} />} hint="final functional telemetry" />
        <Stat label="Total calculated mass" value={fmt(d.total_mass_kg, 4)} unit="kg" hint={`target ${d.satellite?.target_mass_kg} kg`} />
        <Stat label="First natural frequency" value={fmt(d.first_frequency_hz, 4)} unit="Hz" hint="reduced-order model" />
        <Stat label="Active campaign" value={d.active_campaign?.code ?? "none"} hint={d.active_campaign?.current_stage ?? ""} />
        <Stat label="Anomaly events (latest)" value={d.anomaly_count ?? "—"} />
        <Stat label="Simulated Qualification Assessment" value={<Badge value={d.qualification_status} />} hint={d.latest_campaign?.code} />
        <Stat label="Database" value={d.database.status} hint={`${(d.database.database_size_bytes / 1e6).toFixed(1)} MB · ${d.database.raw_telemetry_records.toLocaleString()} raw records`} />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card lg:col-span-2">
          <div className="card-title">Recent telemetry (post-test phase of latest campaign)</div>
          {tele ? (
            <Plot
              height={320}
              data={["battery_temp", "obc_temp"].map((s) => ({
                x: tele.timestamps, y: tele.sensors[s].raw, name: s, type: "scatter", mode: "lines", line: { width: 1 },
              })).concat([{
                x: tele.timestamps, y: tele.sensors.battery_voltage.raw, name: "battery_voltage [V]", type: "scatter",
                mode: "lines", yaxis: "y2", line: { width: 1 },
              } as any])}
              layout={{ yaxis: { title: "°C" }, yaxis2: { title: "V", overlaying: "y", side: "right", gridcolor: "rgba(0,0,0,0)" } }}
            />
          ) : (
            <Empty>No completed campaign yet. Use “Run healthy campaign”.</Empty>
          )}
        </div>
        <div className="card">
          <div className="card-title">Recent campaign activity</div>
          {d.recent_campaigns.length === 0 && <Empty>No campaigns yet.</Empty>}
          <ul className="space-y-2 text-sm">
            {d.recent_campaigns.map((c: Campaign) => (
              <li key={c.id} className="flex items-center justify-between gap-2 border-b border-slate-800 pb-1">
                <div>
                  <div className="mono text-slate-100">{c.code}</div>
                  <div className="text-xs text-slate-400">{c.kind} · {c.scenario}</div>
                </div>
                <div className="flex gap-1"><Badge value={c.status} /> <Badge value={c.qualification_status} /></div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
