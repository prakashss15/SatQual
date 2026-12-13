// Shapes of the main API objects used across pages (only the fields the UI reads).
export interface Campaign {
  id: number;
  code: string;
  name: string;
  kind: string;
  scenario: string;
  telemetry_scenario: string;
  data_source: string;
  seed: number;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "INTERRUPTED";
  current_stage: string | null;
  stage_index: number;
  stage_total: number;
  progress_pct: number;
  error_message: string | null;
  qualification_status: "PASS" | "FAIL" | "INCONCLUSIVE" | null;
  created_at: string;
  finished_at: string | null;
  summary?: any;
}

export interface Stage {
  stage_index: number;
  name: string;
  status: string;
  duration_s: number | null;
  message: string | null;
}

export interface Criterion {
  criterion_id: string;
  description: string;
  value: number | string | null;
  limit: string;
  unit: string;
  operator: string;
  status: "PASS" | "FAIL" | "INCONCLUSIVE";
  explanation: string;
  source: string;
}

export interface CalcRecord {
  category: string;
  name: string;
  symbol: string;
  formula: string;
  substitution: string;
  value: number;
  unit: string;
  assumption: string;
}

export interface Mode {
  mode: number;
  frequency_hz: number;
  mode_type: string;
  effective_mass_fraction: { X: number; Y: number; Z: number };
  residual: number;
  shape: { ux: number[]; uy: number[]; uz: number[]; rz: number[] };
}

export interface Part {
  id: string;
  name: string;
  kind: string;
  subsystem: string;
  structural: boolean;
  center_m: number[];
  size_m: number[];
  mass_kg: number;
  color: string;
}
