import { useCallback, useState } from "react";
import { useApi } from "../hooks/useApi";
import SatelliteModel from "../components/SatelliteModel";
import { ErrorBox, Loading, PageHeader, fmt } from "../components/ui";
import type { Part } from "../types";

interface Geometry {
  envelope_m: number[]; parts: Part[]; cg_m: number[]; total_mass_kg: number; warnings: string[];
  sensor_locations: Record<string, string>; note: string;
}

export default function SatelliteDesign() {
  const { data, error, loading } = useApi<Geometry>("/structural/geometry");
  const [selected, setSelected] = useState<string | null>(null);
  const [exploded, setExploded] = useState(0);
  const onSelect = useCallback((id: string | null) => setSelected(id), []);

  if (loading) return <Loading />;
  if (error || !data) return <ErrorBox message={error} />;
  const part = data.parts.find((p) => p.id === selected);
  const mm = (v: number) => (v * 1000).toFixed(1);

  return (
    <div className="space-y-4">
      <PageHeader title="Satellite Design" subtitle="Simplified parametric visualisation generated from configs/satellite.yaml — not a validated CAD or FE model" />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card lg:col-span-2">
          <div className="mb-2 flex items-center gap-3 text-sm">
            <label className="text-slate-400">Exploded view</label>
            <input type="range" min={0} max={1} step={0.1} value={exploded} onChange={(e) => setExploded(Number(e.target.value))} />
            <span className="text-xs text-slate-500">Drag to rotate · scroll to zoom · click a part · red sphere = CG · yellow = sensors</span>
          </div>
          <SatelliteModel parts={data.parts} cg={data.cg_m} exploded={exploded} selected={selected} onSelect={onSelect}
            sensors={data.sensor_locations} />
        </div>
        <div className="space-y-4">
          <div className="card text-sm">
            <div className="card-title">Envelope and mass</div>
            <div>Envelope: <span className="mono">{data.envelope_m.map(mm).join(" × ")} mm</span></div>
            <div>Total mass: <span className="mono">{fmt(data.total_mass_kg, 5)} kg</span></div>
            <div>CG: <span className="mono">({data.cg_m.map(mm).join(", ")}) mm</span></div>
            <div className="mt-2 text-xs text-slate-400">Geometry warnings: {data.warnings.length ? data.warnings.join("; ") : "none — all parts fit, no overlaps"}</div>
          </div>
          <div className="card text-sm">
            <div className="card-title">Selected component</div>
            {part ? (
              <div className="space-y-1">
                <div className="font-semibold text-slate-50">{part.name}</div>
                <div>Subsystem: {part.subsystem}</div>
                <div>Mass: <span className="mono">{fmt(part.mass_kg, 4)} kg</span> ({part.structural ? "ρ × V" : "configured budget"})</div>
                <div>Size: <span className="mono">{part.size_m.map(mm).join(" × ")} mm</span></div>
                <div>Centre: <span className="mono">({part.center_m.map(mm).join(", ")}) mm</span></div>
              </div>
            ) : (
              <div className="text-slate-400">Click a part in the 3D view or the table below.</div>
            )}
          </div>
        </div>
      </div>
      <div className="card">
        <div className="card-title">Component list (labels, dimensions, masses)</div>
        <table className="table">
          <thead><tr><th>Part</th><th>Kind</th><th>Subsystem</th><th>Size [mm]</th><th>Centre [mm]</th><th>Mass [kg]</th></tr></thead>
          <tbody>
            {data.parts.map((p) => (
              <tr key={p.id} onClick={() => setSelected(p.id)} className={`cursor-pointer ${p.id === selected ? "bg-cyan-900/40" : "hover:bg-navy-800"}`}>
                <td><span className="mr-2 inline-block h-2 w-2 rounded-sm" style={{ background: p.color }} />{p.name}</td>
                <td>{p.kind}</td><td>{p.subsystem}</td>
                <td className="mono">{p.size_m.map(mm).join(" × ")}</td>
                <td className="mono">{p.center_m.map(mm).join(", ")}</td>
                <td className="mono">{fmt(p.mass_kg, 4)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
