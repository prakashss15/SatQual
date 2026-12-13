// Small shared UI pieces: loading / error / empty states, status badges, stat tiles, number formatting.
import { AlertTriangle, Loader2 } from "lucide-react";
import type { ReactNode } from "react";

export function Loading({ text = "Loading..." }: { text?: string }) {
  return (
    <div className="flex items-center gap-2 p-4 text-sm text-slate-400" role="status">
      <Loader2 className="h-4 w-4 animate-spin" /> {text}
    </div>
  );
}

export function ErrorBox({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="flex items-start gap-2 rounded-md border border-red-700 bg-red-950/50 p-3 text-sm text-red-200" role="alert">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /> <span>{message}</span>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-dashed border-slate-700 p-6 text-center text-sm text-slate-400">{children}</div>;
}

const COLORS: Record<string, string> = {
  PASS: "bg-emerald-600", NORMAL: "bg-emerald-600", COMPLETED: "bg-emerald-600",
  FAIL: "bg-red-600", CRITICAL: "bg-red-600", FAILED: "bg-red-600",
  WARNING: "bg-amber-600", INCONCLUSIVE: "bg-amber-600", INTERRUPTED: "bg-amber-600",
  RUNNING: "bg-cyan-600", PENDING: "bg-slate-600", UNKNOWN: "bg-slate-600",
};

export function Badge({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="text-slate-500">—</span>;
  return <span className={`rounded px-2 py-0.5 text-xs font-semibold text-white ${COLORS[value] ?? "bg-slate-600"}`}>{value}</span>;
}

export function Stat({ label, value, unit, hint }: { label: string; value: ReactNode; unit?: string; hint?: string }) {
  return (
    <div className="card">
      <div className="text-xs uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-50">
        {value ?? "—"} {unit && <span className="text-sm font-normal text-slate-400">{unit}</span>}
      </div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

/** Format a number for display; null/undefined -> "—". */
export function fmt(v: number | null | undefined, digits = 4): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (v === 0) return "0";
  const a = Math.abs(v);
  if (a >= 1e5 || a < 1e-3) return v.toExponential(Math.max(1, digits - 1));
  return Number(v.toPrecision(digits)).toString();
}

export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-slate-50">{title}</h1>
        {subtitle && <p className="text-sm text-slate-400">{subtitle}</p>}
      </div>
      <div className="flex gap-2">{children}</div>
    </div>
  );
}

/** Show the simple (number / string / boolean) fields of a result object as a two-column table. */
export function KeyValues({ obj, digits = 5 }: { obj: Record<string, any> | null | undefined; digits?: number }) {
  if (!obj) return null;
  const rows = Object.entries(obj).filter(([, v]) => v === null || ["number", "string", "boolean"].includes(typeof v));
  return (
    <table className="table">
      <tbody>
        {rows.map(([k, v]) => (
          <tr key={k}>
            <td className="text-slate-400">{k}</td>
            <td className="mono">{typeof v === "number" ? fmt(v, digits) : v === null ? "—" : String(v)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Table of calculation records: formula, substitution, result, assumption (shown on every calculation page). */
export function CalcTable({ rows }: { rows: { category: string; name: string; symbol: string; formula: string; substitution: string; value: number; unit: string; assumption: string }[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead><tr><th>Quantity</th><th>Formula</th><th>Substitution</th><th>Result</th><th>Assumption</th></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td>{r.name} <span className="mono text-slate-400">{r.symbol}</span></td>
              <td className="mono">{r.formula}</td>
              <td className="mono text-xs text-slate-400">{r.substitution}</td>
              <td className="mono whitespace-nowrap">{fmt(r.value, 5)} {r.unit}</td>
              <td className="text-xs text-slate-400">{r.assumption}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Simple tab bar. */
export function Tabs({ tabs, value, onChange }: { tabs: string[]; value: string; onChange: (t: string) => void }) {
  return (
    <div className="mb-3 flex flex-wrap gap-1 border-b border-slate-700">
      {tabs.map((t) => (
        <button key={t} onClick={() => onChange(t)}
          className={`px-3 py-1.5 text-sm ${t === value ? "border-b-2 border-cyan-400 text-cyan-300" : "text-slate-400 hover:text-slate-200"}`}>
          {t}
        </button>
      ))}
    </div>
  );
}
