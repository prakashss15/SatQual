import { useEffect } from "react";
import { useApi } from "../hooks/useApi";
import type { Campaign } from "../types";

/**
 * Pick any completed campaign that has telemetry (qualification campaigns AND standalone telemetry runs / uploads).
 * Defaults to the campaign chosen in the top bar.
 */
export default function CampaignPicker({ value, onChange, fallback }: {
  value: number | null; onChange: (id: number) => void; fallback: number | null;
}) {
  const { data } = useApi<Campaign[]>("/campaigns?status=COMPLETED");
  useEffect(() => {
    if (value === null && data && data.length) onChange(fallback ?? data[0].id);
  }, [data, value, fallback, onChange]);
  return (
    <select className="input" aria-label="Campaign" value={value ?? ""} onChange={(e) => onChange(Number(e.target.value))}>
      {(data ?? []).map((c) => (
        <option key={c.id} value={c.id}>{c.code} · {c.kind} · {c.scenario} · {c.name}</option>
      ))}
    </select>
  );
}
