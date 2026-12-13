// Tiny wrapper around fetch for the Flask API. Every response is {ok, data} or {ok:false, error}.
export const API_BASE = "/api";

export class ApiError extends Error {
  status: number;
  details: unknown;
  constructor(message: string, status: number, details?: unknown) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_BASE + path, {
      method,
      headers: body instanceof FormData || body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Cannot reach the backend. Is Flask running on port 5000?", 0);
  }
  let json: any = null;
  try {
    json = await res.json();
  } catch {
    throw new ApiError(`Unexpected response (${res.status})`, res.status);
  }
  if (!res.ok || json.ok === false) {
    const details = Array.isArray(json?.details)
      ? json.details.map((d: any) => (d.field ? `${d.field}: ${d.message}` : String(d))).join("; ")
      : "";
    throw new ApiError((json?.error ?? `Request failed (${res.status})`) + (details ? ` — ${details}` : ""), res.status, json?.details);
  }
  return json.data as T;
}

export const api = {
  get: <T,>(path: string) => request<T>("GET", path),
  post: <T,>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T,>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  upload: <T,>(path: string, form: FormData) => request<T>("POST", path, form),
  /** URL for a file download (opened by the browser). */
  url: (path: string) => API_BASE + path,
};

/** Build a query string from an object, skipping empty values. */
export function qs(params: Record<string, string | number | undefined | null>): string {
  const p = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return p.length ? "?" + p.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&") : "";
}
