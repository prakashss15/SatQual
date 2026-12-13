import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useAction, useApi } from "../hooks/useApi";
import { useCampaign } from "../hooks/CampaignContext";
import Plot from "../components/Plot";
import { Badge, ErrorBox, KeyValues, Loading, PageHeader, fmt } from "../components/ui";
import type { Mode } from "../types";

/** Main displacement component of a mode (for the mode-shape plot). */
function mainComponent(m: Mode): "ux" | "uy" | "uz" | "rz" {
  if (m.mode_type.startsWith("Torsion")) return "rz";
  if (m.mode_type.startsWith("Axial")) return "uz";
  return m.mode_type.includes("Y") ? "uy" : "ux";
}

export default function ModalAnalysis() {
  const [factor, setFactor] = useState(1.0);
  const [selected, setSelected] = useState(0);
  const modal = useAction<any>();
  const { selectedId } = useCampaign();
  const compare = useApi<any>(selectedId ? `/campaigns/${selectedId}/series/pre_post_comparison` : null);

  function run() { modal.run(() => api.post("/structural/modal", { stiffness_factor: factor })); }
  useEffect(() => { run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const r = modal.result;
  const modes: Mode[] = r?.modes ?? [];
  const m = modes[selected];
  const zmm = (r?.z_m ?? []).map((z: number) => z * 1000);

  return (
    <div className="space-y-4">
      <PageHeader title="Modal Analysis" subtitle="Reduced-order beam model (rail group + lumped component masses), clamped base — not a full 3D FEA">
        <label className="label">Stiffness factor
          <input className="input w-24" type="number" step="0.05" min="0.05" max="1.5" value={factor} onChange={(e) => setFactor(Number(e.target.value))} />
        </label>
        <button className="btn" onClick={run} disabled={modal.running}>{modal.running ? "Solving..." : "Solve eigenproblem"}</button>
      </PageHeader>
      {modal.running && !r && <Loading />}
      <ErrorBox message={modal.error} />
      {r && (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="card">
              <div className="card-title">Natural frequencies</div>
              <table className="table">
                <thead><tr><th>Mode</th><th>f [Hz]</th><th>Type</th><th>Eff. mass X</th><th>Eff. mass Y</th><th>Eff. mass Z</th><th>Residual</th></tr></thead>
                <tbody>
                  {modes.map((x, i) => (
                    <tr key={x.mode} onClick={() => setSelected(i)} className={`cursor-pointer ${i === selected ? "bg-cyan-900/40" : "hover:bg-navy-800"}`}>
                      <td>{x.mode}</td><td className="mono">{fmt(x.frequency_hz, 5)}</td><td>{x.mode_type}</td>
                      {(["X", "Y", "Z"] as const).map((d) => <td key={d} className="mono">{fmt(x.effective_mass_fraction[d], 3)}</td>)}
                      <td className="mono">{fmt(x.residual, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-slate-500">Effective-mass fractions show how much mass each mode moves in each direction. Click a row to plot its shape.</p>
            </div>
            <div className="card">
              <div className="card-title">Mode {m?.mode} shape — {m?.mode_type}, {fmt(m?.frequency_hz, 5)} Hz</div>
              {m && (
                <Plot height={360} data={[{
                  x: m.shape[mainComponent(m)], y: zmm, type: "scatter", mode: "lines+markers", name: mainComponent(m),
                  line: { color: "#22d3ee" },
                }, { x: zmm.map(() => 0), y: zmm, type: "scatter", mode: "lines", name: "undeformed", line: { color: "#475569", dash: "dot" } }]}
                  layout={{ xaxis: { title: `normalised ${mainComponent(m)}`, range: [-1.2, 1.2] }, yaxis: { title: "height z [mm]" } }} />
              )}
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="card">
              <div className="card-title">Model checks</div>
              <KeyValues obj={r.checks} />
            </div>
            <div className="card">
              <div className="card-title">Benchmark: uniform cantilever</div>
              <p className="mb-2 text-xs text-slate-400">{r.benchmark.description}</p>
              <table className="table">
                <thead><tr><th>Mode</th><th>FE [Hz]</th><th>Analytical [Hz]</th><th>Error</th></tr></thead>
                <tbody>
                  {r.benchmark.numerical_hz.map((f: number, i: number) => (
                    <tr key={i}><td>{i + 1}</td><td className="mono">{fmt(f, 6)}</td><td className="mono">{fmt(r.benchmark.analytical_hz[i], 6)}</td>
                      <td className="mono">{fmt(100 * r.benchmark.relative_error[i], 3)} %</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="card">
              <div className="card-title">Rayleigh SDOF estimate vs beam model</div>
              <table className="table">
                <thead><tr><th>Axis</th><th>SDOF [Hz]</th><th>Beam [Hz]</th><th>Diff.</th></tr></thead>
                <tbody>
                  {Object.entries(r.sdof_comparison).map(([ax, v]: [string, any]) => (
                    <tr key={ax}><td>{ax}</td><td className="mono">{fmt(v.sdof_hz, 5)}</td><td className="mono">{fmt(v.fe_hz, 5)}</td>
                      <td className="mono">{fmt(v.difference_pct, 3)} %</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-slate-500">The single-degree-of-freedom Rayleigh estimate is an upper bound, so it is expected to be higher.</p>
            </div>
          </div>
        </>
      )}

      <div className="card">
        <div className="card-title">Pre-test vs post-test modes (selected campaign, matched by MAC)</div>
        {!selectedId && <p className="text-sm text-slate-400">Select a completed campaign in the top bar.</p>}
        <ErrorBox message={compare.error} />
        {compare.data && (
          <table className="table">
            <thead><tr>{Object.keys(compare.data.columns).map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>
              {compare.data.columns[Object.keys(compare.data.columns)[0]].map((_: any, i: number) => (
                <tr key={i}>
                  {Object.entries(compare.data.columns).map(([c, col]: [string, any]) => (
                    <td key={c} className="mono">{typeof col[i] === "number" ? fmt(col[i], 5) : c === "status" ? <Badge value={col[i]} /> : String(col[i] ?? "—")}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
