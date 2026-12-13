import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useAction } from "../hooks/useApi";
import Plot from "../components/Plot";
import { CalcTable, ErrorBox, Loading, PageHeader, Stat, Tabs, fmt } from "../components/ui";

export default function StructuralCalculations() {
  const [factor, setFactor] = useState(1.0);
  const [rail, setRail] = useState(8.5);       // rail cross-section side [mm]
  const [tab, setTab] = useState("Mass");
  const calc = useAction<any>();

  function run() {
    calc.run(() => api.post("/structural/calculate", {
      stiffness_factor: factor,
      overrides: { geometry: { rail: { side_m: rail / 1000 } } },
    }));
  }
  useEffect(() => { run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const r = calc.result;
  return (
    <div className="space-y-4">
      <PageHeader title="Structural Calculations" subtitle="Mass budget, centre of gravity, inertia, stiffness and equivalent static stress — every formula shown" />
      <div className="card flex flex-wrap items-end gap-3">
        <label className="label">Stiffness factor (1.0 = nominal)
          <input className="input" type="number" step="0.05" min="0.05" max="1.5" value={factor} onChange={(e) => setFactor(Number(e.target.value))} />
        </label>
        <label className="label">Rail section side [mm]
          <input className="input" type="number" step="0.5" min="4" max="15" value={rail} onChange={(e) => setRail(Number(e.target.value))} />
        </label>
        <button className="btn" onClick={run} disabled={calc.running}>{calc.running ? "Calculating..." : "Recalculate"}</button>
        <span className="text-xs text-slate-500">Inputs are temporary — configs/satellite.yaml is not changed.</span>
      </div>
      {calc.running && !r && <Loading />}
      <ErrorBox message={calc.error} />
      {r && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Total mass" value={fmt(r.mass.total_mass_kg, 5)} unit="kg" hint={`target ${r.mass.target_mass_kg} kg (${fmt(r.mass.mass_deviation_pct, 3)} %)`} />
            <Stat label="CG height" value={fmt(r.mass.cg_m[2] * 1000, 4)} unit="mm" hint="from base plane" />
            <Stat label="Lateral tip stiffness" value={fmt(r.stiffness.k_tip_x_N_m, 4)} unit="N/m" />
            <Stat label="Factor of safety (yield)" value={fmt(r.stress.factor_of_safety, 4)} hint={`required ≥ ${r.stress.fos_required}; MoS ${fmt(r.stress.margin_of_safety, 4)}`} />
          </div>
          {r.geometry_warnings.length > 0 && <ErrorBox message={"Geometry warnings: " + r.geometry_warnings.join("; ")} />}
          <div className="card">
            <Tabs tabs={["Mass", "Stiffness", "Stress"]} value={tab} onChange={setTab} />
            {tab === "Mass" && (
              <div className="space-y-3">
                <Plot height={320} data={[{
                  type: "bar", orientation: "h", y: r.mass.budget.map((b: any) => b.name), x: r.mass.budget.map((b: any) => b.mass_kg),
                  marker: { color: r.mass.budget.map((b: any) => (b.structural ? "#94a3b8" : "#22d3ee")) },
                }]} layout={{ xaxis: { title: "mass [kg]" }, margin: { l: 160 } }} />
                <p className="text-xs text-slate-500">Grey = structure (mass = density × volume), cyan = components (configured budget values).</p>
                <CalcTable rows={r.mass.calculations} />
              </div>
            )}
            {tab === "Stiffness" && (
              <div className="space-y-3">
                <table className="table">
                  <thead><tr><th>Direction</th><th>k [N/m]</th><th>Generalised mass [kg]</th><th>f<sub>n</sub> Rayleigh SDOF [Hz]</th><th>ζ</th></tr></thead>
                  <tbody>
                    {Object.entries(r.stiffness.sdof).map(([ax, s]: [string, any]) => (
                      <tr key={ax}><td>{ax}</td><td className="mono">{fmt(s.k_N_m, 5)}</td><td className="mono">{fmt(s.m_kg, 4)}</td>
                        <td className="mono">{fmt(s.fn_hz, 5)}</td><td className="mono">{fmt(s.zeta, 3)}</td></tr>
                    ))}
                  </tbody>
                </table>
                <CalcTable rows={r.stiffness.calculations} />
              </div>
            )}
            {tab === "Stress" && (
              <div className="space-y-3">
                <CalcTable rows={r.stress.calculations} />
                <div className="text-sm text-slate-300">Effects NOT included in this hand calculation:</div>
                <ul className="list-disc pl-6 text-sm text-slate-400">{r.stress.omitted_effects.map((e: string) => <li key={e}>{e}</li>)}</ul>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
