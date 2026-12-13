import { useState } from "react";
import { Download, HardDrive } from "lucide-react";
import { api, qs } from "../services/api";
import { useAction, useApi } from "../hooks/useApi";
import { ErrorBox, Loading, PageHeader, Stat } from "../components/ui";

interface TableInfo { name: string; description: string; rows: number; columns: { name: string; type: string }[] }

export default function DatabaseExplorer() {
  const stats = useApi<any>("/database/statistics");
  const tables = useApi<TableInfo[]>("/database/tables");
  const perf = useApi<any>("/database/performance");
  const [table, setTable] = useState("campaigns");
  const [campaignId, setCampaignId] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const filter = { campaign_id: campaignId, search, page, page_size: 50, order: "desc" };
  const recs = useApi<any>(`/database/records/${table}${qs(filter)}`);
  const backup = useAction<any>();

  const s = stats.data;
  return (
    <div className="space-y-4">
      <PageHeader title="Database Explorer" subtitle="Member 2 — SQLite archive: browse allow-listed tables, filter, paginate and export (no free-form SQL)">
        <button className="btn-secondary" onClick={() => backup.run(() => api.post("/database/backup"))} disabled={backup.running}>
          <HardDrive className="h-4 w-4" /> {backup.running ? "Backing up..." : "Back up database"}
        </button>
      </PageHeader>
      <ErrorBox message={backup.error} />
      {backup.result && <div className="text-sm text-emerald-300">Backup written: {backup.result.backup_file} ({(backup.result.size_bytes / 1e6).toFixed(2)} MB)</div>}

      {s && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Database file" value={s.database_file} hint={`${(s.database_size_bytes / 1e6).toFixed(1)} MB · SQLite ${s.sqlite_version}`} />
          <Stat label="Raw telemetry records" value={s.raw_telemetry_records.toLocaleString()} hint={`${s.processed_telemetry_records.toLocaleString()} processed`} />
          <Stat label="Campaigns" value={s.campaigns} hint={`${s.completed_campaigns} completed`} />
          <Stat label="Settings" value={s.journal_mode} hint={`foreign keys ${s.foreign_keys ? "ON" : "OFF"} · stats query ${s.query_ms} ms`} />
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-4">
        <div className="card">
          <div className="card-title">Tables</div>
          {tables.loading && <Loading />}
          <ul className="space-y-1 text-sm">
            {(tables.data ?? []).map((t) => (
              <li key={t.name}>
                <button className={`w-full rounded px-2 py-1 text-left ${t.name === table ? "bg-cyan-900/50 text-cyan-200" : "hover:bg-navy-800"}`}
                  title={t.description} onClick={() => { setTable(t.name); setPage(1); }}>
                  {t.name} <span className="float-right mono text-xs text-slate-500">{t.rows.toLocaleString()}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="card lg:col-span-3">
          <div className="mb-2 flex flex-wrap items-end gap-2">
            <label className="label">Campaign id<input className="input w-24" value={campaignId} onChange={(e) => { setCampaignId(e.target.value.replace(/\D/g, "")); setPage(1); }} /></label>
            <label className="label">Search text<input className="input" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} /></label>
            <a className="btn-secondary" href={api.url(`/database/export/${table}${qs({ campaign_id: campaignId, search, format: "csv" })}`)}><Download className="h-4 w-4" /> CSV</a>
            <a className="btn-secondary" href={api.url(`/database/export/${table}${qs({ campaign_id: campaignId, search, format: "json" })}`)}><Download className="h-4 w-4" /> JSON</a>
          </div>
          <p className="mb-2 text-xs text-slate-400">{tables.data?.find((t) => t.name === table)?.description}</p>
          {recs.loading && <Loading />}
          <ErrorBox message={recs.error} />
          {recs.data && (
            <>
              <div className="max-h-[480px] overflow-auto">
                <table className="table">
                  <thead className="sticky top-0 bg-navy-900"><tr>{recs.data.columns.map((c: string) => <th key={c}>{c}</th>)}</tr></thead>
                  <tbody>
                    {recs.data.records.map((r: any, i: number) => (
                      <tr key={i}>{recs.data.columns.map((c: string) => (
                        <td key={c} className="mono max-w-xs truncate text-xs" title={String(r[c] ?? "")}>
                          {r[c] === null || r[c] === undefined ? "—" : typeof r[c] === "object" ? JSON.stringify(r[c]) : String(r[c])}
                        </td>
                      ))}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-2 flex items-center gap-2 text-sm">
                <button className="btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                <span>Page {recs.data.page} / {Math.max(recs.data.pages, 1)} · {recs.data.total.toLocaleString()} rows · query {recs.data.query_ms} ms</span>
                <button className="btn-secondary" disabled={page >= recs.data.pages} onClick={() => setPage(page + 1)}>Next</button>
              </div>
            </>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-title">Performance benchmark (from scripts/validate_project.py)</div>
        {perf.data ? <pre className="mono max-h-64 overflow-auto text-xs text-slate-300">{JSON.stringify(perf.data, null, 2)}</pre>
          : <p className="text-sm text-slate-400">No benchmark yet. Run <span className="mono">python scripts/validate_project.py</span>.</p>}
      </div>
    </div>
  );
}
