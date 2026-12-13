import { useState } from "react";
import { api } from "../services/api";
import { useAction, useApi } from "../hooks/useApi";
import { useCampaign } from "../hooks/CampaignContext";
import Plot from "../components/Plot";
import { ErrorBox, KeyValues, Loading, PageHeader, Tabs, fmt } from "../components/ui";

const TABS = ["Free vibration", "Sine sweep", "Random vibration", "FFT", "PSD", "Campaign pre vs post"];
const G0 = 9.80665;

/** Vertical dashed lines at the natural frequencies (helps to read FRF / FFT / PSD plots). */
function modeLines(modes: { frequency_hz: number }[] | undefined) {
  return (modes ?? []).map((m) => ({
    type: "line", x0: m.frequency_hz, x1: m.frequency_hz, yref: "paper", y0: 0, y1: 1,
    line: { dash: "dot", width: 1, color: "#a78bfa" },
  }));
}

export default function VibrationAnalysis() {
  const [tab, setTab] = useState(TABS[0]);
  const [axis, setAxis] = useState("X");
  const [factor, setFactor] = useState(1.0);
  const [amp, setAmp] = useState(0.5);
  const [seed, setSeed] = useState(7);
  const free = useAction<any>();
  const sine = useAction<any>();
  const rand = useAction<any>();
  const { selectedId } = useCampaign();
  const prepost = useApi<any>(tab === TABS[5] && selectedId ? `/campaigns/${selectedId}/series/sine_sweep` : null);

  const common = { axis, stiffness_factor: factor };
  const runFree = () => free.run(() => api.post("/vibration/free", common));
  const runSine = () => sine.run(() => api.post("/vibration/sine-sweep", { ...common, amplitude_g: amp }));
  const runRandom = () => rand.run(() => api.post("/vibration/random", { ...common, seed }));
  const busy = free.running || sine.running || rand.running;

  return (
    <div className="space-y-4">
      <PageHeader title="Vibration Analysis" subtitle="Simulated vibration tests on the reduced-order model (base excitation, modal superposition)" />
      <div className="card flex flex-wrap items-end gap-3">
        <label className="label">Excitation axis
          <select className="input" value={axis} onChange={(e) => setAxis(e.target.value)}><option>X</option><option>Y</option><option>Z</option></select>
        </label>
        <label className="label">Stiffness factor
          <input className="input w-24" type="number" step="0.05" min="0.05" max="1.5" value={factor} onChange={(e) => setFactor(Number(e.target.value))} />
        </label>
        <label className="label">Sine amplitude [g]
          <input className="input w-24" type="number" step="0.1" min="0.1" max="20" value={amp} onChange={(e) => setAmp(Number(e.target.value))} />
        </label>
        <label className="label">Random seed
          <input className="input w-24" type="number" min="0" value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
        </label>
        <span className="text-xs text-slate-500">Profiles come from configs/qualification_profile.yaml. Responses at the payload location.</span>
      </div>

      <div className="card">
        <Tabs tabs={TABS} value={tab} onChange={setTab} />
        {busy && <Loading text="Simulating..." />}

        {tab === "Free vibration" && (
          <div className="space-y-3">
            <button className="btn" onClick={runFree} disabled={busy}>Run free vibration</button>
            <ErrorBox message={free.error} />
            {free.result && (
              <div className="grid gap-4 lg:grid-cols-3">
                <div className="lg:col-span-2">
                  <Plot height={340} data={[
                    { x: free.result.series.t, y: free.result.series.x_num.map((v: number) => v * 1e3), name: "numerical (ODE)", type: "scatter", mode: "lines" },
                    { x: free.result.series.t, y: free.result.series.x_ana.map((v: number) => v * 1e3), name: "analytical", type: "scatter", mode: "lines", line: { dash: "dot" } },
                    { x: free.result.series.t, y: free.result.series.envelope.map((v: number) => v * 1e3), name: "decay envelope", type: "scatter", mode: "lines", line: { color: "#64748b" } },
                  ]} layout={{ xaxis: { title: "time [s]" }, yaxis: { title: "displacement [mm]" } }} />
                </div>
                <KeyValues obj={free.result.summary} />
              </div>
            )}
          </div>
        )}

        {tab === "Sine sweep" && (
          <div className="space-y-3">
            <button className="btn" onClick={runSine} disabled={busy}>Run sine sweep</button>
            <ErrorBox message={sine.error} />
            {sine.result && (
              <div className="grid gap-4 lg:grid-cols-3">
                <div className="space-y-3 lg:col-span-2">
                  <Plot height={300} data={[{ x: sine.result.frf.f, y: sine.result.frf.transmissibility, type: "scatter", mode: "lines", name: "|T|" }]}
                    layout={{ xaxis: { title: "frequency [Hz]", type: "log" }, yaxis: { title: "transmissibility |T|", type: "log" }, shapes: modeLines(sine.result.modes) }} />
                  <Plot height={260} data={[
                    { x: sine.result.time.t, y: sine.result.time.abs_accel_g, type: "scatter", mode: "lines", name: "response [g]", line: { width: 1 } },
                    { x: sine.result.time.t, y: sine.result.time.base_g, type: "scatter", mode: "lines", name: "base input [g]", line: { width: 1 } },
                  ]} layout={{ xaxis: { title: "time [s] (fast chirp, time-domain check)" }, yaxis: { title: "g" } }} />
                </div>
                <KeyValues obj={sine.result.summary} />
              </div>
            )}
          </div>
        )}

        {tab === "Random vibration" && (
          <div className="space-y-3">
            <button className="btn" onClick={runRandom} disabled={busy}>Run random vibration</button>
            <ErrorBox message={rand.error} />
            {rand.result && (
              <div className="grid gap-4 lg:grid-cols-3">
                <div className="lg:col-span-2">
                  <Plot height={340} data={[
                    { x: rand.result.time.t, y: rand.result.time.abs_accel_g, type: "scatter", mode: "lines", name: "response [g]", line: { width: 1 } },
                    { x: rand.result.time.t, y: rand.result.time.base_g, type: "scatter", mode: "lines", name: "base input [g]", line: { width: 1 } },
                  ]} layout={{ xaxis: { title: "time [s]" }, yaxis: { title: "acceleration [g]" } }} />
                </div>
                <KeyValues obj={rand.result.summary} />
              </div>
            )}
          </div>
        )}

        {(tab === "FFT" || tab === "PSD") && !rand.result && (
          <div className="space-y-2">
            <p className="text-sm text-slate-400">FFT and PSD are computed from the random-vibration time history.</p>
            <button className="btn" onClick={runRandom} disabled={busy}>Run random vibration</button>
            <ErrorBox message={rand.error} />
          </div>
        )}

        {tab === "FFT" && rand.result && (
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <Plot height={340} data={[
                { x: rand.result.fft.f, y: rand.result.fft.response_amp_g, type: "scatter", mode: "lines", name: "response", line: { width: 1 } },
                { x: rand.result.fft.f, y: rand.result.fft.input_amp_g, type: "scatter", mode: "lines", name: "input", line: { width: 1 } },
              ]} layout={{ xaxis: { title: "frequency [Hz]" }, yaxis: { title: "amplitude [g]", type: "log" }, shapes: modeLines(rand.result.modes) }} />
              <p className="text-xs text-slate-500">Purple dotted lines = natural frequencies from the modal analysis.</p>
            </div>
            <div className="space-y-2">
              <KeyValues obj={rand.result.fft_summary} />
              <table className="table">
                <thead><tr><th>Peak [Hz]</th><th>Classification</th></tr></thead>
                <tbody>
                  {(rand.result.fft_summary.peaks ?? []).map((p: any, i: number) => (
                    <tr key={i}><td className="mono">{fmt(p.frequency_hz, 5)}</td><td className="text-xs">{p.classification}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === "PSD" && rand.result && (
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <Plot height={360} data={[
                { x: rand.result.psd.f, y: rand.result.psd.target_g2, name: "target profile", type: "scatter", mode: "lines", line: { width: 2, color: "#f8fafc" } },
                { x: rand.result.psd.f, y: rand.result.psd.input_g2, name: "input (Welch)", type: "scatter", mode: "lines", line: { width: 1 } },
                { x: rand.result.psd.f, y: rand.result.psd.response_g2, name: "response (Welch)", type: "scatter", mode: "lines", line: { width: 1 } },
                { x: rand.result.psd.f, y: rand.result.psd.response_analytical_g2, name: "response (|T|² × input)", type: "scatter", mode: "lines", line: { dash: "dot" } },
              ]} layout={{ xaxis: { title: "frequency [Hz]", type: "log" }, yaxis: { title: "PSD [g²/Hz]", type: "log" }, shapes: modeLines(rand.result.modes) }} />
            </div>
            <div className="text-sm">
              <div>Input RMS: <span className="mono">{fmt(rand.result.summary.input_rms_g, 5)} g</span></div>
              <div>Response RMS (time history): <span className="mono">{fmt(rand.result.summary.response_rms_g, 5)} g</span></div>
              <div>Response RMS (analytical): <span className="mono">{fmt(rand.result.summary.response_rms_analytical_g, 5)} g</span></div>
              <div>Response 3σ: <span className="mono">{fmt(rand.result.summary.response_3sigma_g, 5)} g</span></div>
              <p className="mt-2 text-xs text-slate-500">The analytical curve uses the model transmissibility; agreement with the Welch estimate checks the time-domain simulation.</p>
            </div>
          </div>
        )}

        {tab === "Campaign pre vs post" && (
          <div>
            {!selectedId && <p className="text-sm text-slate-400">Select a completed campaign in the top bar.</p>}
            {prepost.loading && <Loading />}
            <ErrorBox message={prepost.error} />
            {prepost.data && (
              <Plot height={360} data={[
                { x: prepost.data.columns.frequency_hz, y: prepost.data.columns.transmissibility_pre, name: "pre-test", type: "scatter", mode: "lines" },
                { x: prepost.data.columns.frequency_hz, y: prepost.data.columns.transmissibility_post, name: "post-test", type: "scatter", mode: "lines" },
              ]} layout={{ xaxis: { title: "frequency [Hz]", type: "log" }, yaxis: { title: "|T|", type: "log" } }} />
            )}
            <p className="text-xs text-slate-500">Archived sine-sweep transmissibility from the campaign; a shift of the resonance indicates stiffness change. Accelerations: 1 g = {G0} m/s².</p>
          </div>
        )}
      </div>
    </div>
  );
}
