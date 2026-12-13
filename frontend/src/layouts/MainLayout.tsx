import { NavLink, Outlet } from "react-router-dom";
import {
  Activity, BarChart3, BookOpen, Box, Database, FileDown, Gauge, HeartPulse, Radar, Rocket, Satellite, Waves,
} from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useCampaign } from "../hooks/CampaignContext";

const NAV = [
  { to: "/", label: "Mission Overview", icon: Gauge },
  { to: "/design", label: "Satellite Design", icon: Box },
  { to: "/telemetry", label: "Telemetry Simulator", icon: Radar },
  { to: "/health", label: "Health Monitoring", icon: HeartPulse },
  { to: "/anomalies", label: "Anomaly Analysis", icon: Activity },
  { to: "/structural", label: "Structural Calculations", icon: BarChart3 },
  { to: "/modal", label: "Modal Analysis", icon: Waves },
  { to: "/vibration", label: "Vibration Analysis", icon: Waves },
  { to: "/campaign", label: "Qualification Campaign", icon: Rocket },
  { to: "/database", label: "Database Explorer", icon: Database },
  { to: "/reports", label: "Reports & Datasets", icon: FileDown },
  { to: "/methodology", label: "Methodology", icon: BookOpen },
];

function StatusDot({ ok, label }: { ok: boolean | null; label: string }) {
  const color = ok === null ? "bg-slate-500" : ok ? "bg-emerald-500" : "bg-red-500";
  return (
    <span className="flex items-center gap-1.5 text-xs text-slate-300">
      <span className={`h-2 w-2 rounded-full ${color}`} /> {label}
    </span>
  );
}

export default function MainLayout() {
  const { campaigns, selectedId, select } = useCampaign();
  const [health, setHealth] = useState<{ backend: boolean | null; db: boolean | null }>({ backend: null, db: null });

  // Poll backend health every 10 s so the status lights stay truthful.
  useEffect(() => {
    let alive = true;
    const check = async () => {
      try {
        const h = await api.get<{ database: string }>("/health");
        if (alive) setHealth({ backend: true, db: h.database === "connected" });
      } catch {
        if (alive) setHealth({ backend: false, db: false });
      }
    };
    check();
    const t = setInterval(check, 10000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  return (
    <div className="flex min-h-screen">
      <aside className="w-60 shrink-0 border-r border-slate-800 bg-navy-900">
        <div className="flex items-center gap-2 border-b border-slate-800 px-4 py-4">
          <Satellite className="h-6 w-6 text-cyan-400" />
          <div>
            <div className="font-semibold text-slate-50">SatQual</div>
            <div className="text-[10px] leading-tight text-slate-400">Small-Satellite Health Monitoring and Structural Qualification Platform</div>
          </div>
        </div>
        <nav className="p-2">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `mb-0.5 flex items-center gap-2 rounded-md px-3 py-2 text-sm ${isActive ? "bg-cyan-900/50 text-cyan-200" : "text-slate-300 hover:bg-navy-800"}`
              }
            >
              <Icon className="h-4 w-4" /> {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-navy-900 px-5 py-2.5">
          <div className="flex items-center gap-2 text-sm">
            <span className="text-slate-400">Campaign</span>
            <select
              className="input w-80"
              value={selectedId ?? ""}
              onChange={(e) => select(e.target.value ? Number(e.target.value) : null)}
              aria-label="Campaign selector"
            >
              <option value="">— none —</option>
              {campaigns.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code} · {c.scenario} · {c.status}
                  {c.qualification_status ? ` · ${c.qualification_status}` : ""}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-4">
            <StatusDot ok={health.backend} label="Backend" />
            <StatusDot ok={health.db} label="SQLite" />
          </div>
        </header>
        <main className="flex-1 overflow-auto p-5">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
