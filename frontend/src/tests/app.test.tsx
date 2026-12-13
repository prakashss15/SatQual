// Frontend tests: form validation, API wrapper, loading / error states, plot rendering and download links.
// The backend is not needed: fetch is mocked, and Plotly is replaced by a stub (jsdom has no canvas/WebGL).
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const plotCalls: any[] = [];
vi.mock("plotly.js-basic-dist-min", () => ({
  default: { react: (_el: unknown, data: unknown) => plotCalls.push(data), purge: () => {}, Plots: { resize: () => {} } },
}));

import { api, qs } from "../services/api";
import Plot from "../components/Plot";
import { validateTelemetryForm } from "../pages/TelemetrySimulator";
import Overview from "../pages/Overview";
import Reports from "../pages/Reports";
import { CampaignProvider } from "../hooks/CampaignContext";

/** Mock fetch: map a URL substring to the JSON body returned. */
function mockFetch(routes: Record<string, { status?: number; body: unknown }>) {
  const fn = vi.fn(async (url: string) => {
    const key = Object.keys(routes).find((k) => url.includes(k));
    if (!key) return new Response(JSON.stringify({ ok: false, error: "not mocked" }), { status: 404 });
    const r = routes[key];
    return new Response(JSON.stringify(r.body), { status: r.status ?? 200 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  plotCalls.length = 0;
});

describe("telemetry form validation", () => {
  it("accepts a valid form", () => {
    expect(validateTelemetryForm(5000, 42, [{ fault_type: "sensor_spike", sensor: "", start_index: 10, duration_samples: 5, severity: "critical" }])).toEqual([]);
  });
  it("rejects bad sample count, negative seed and out-of-range fault", () => {
    const errs = validateTelemetryForm(50, -1, [{ fault_type: "sensor_spike", sensor: "", start_index: 60, duration_samples: 0, severity: "warning" }]);
    expect(errs.length).toBe(4);
    expect(errs.join(" ")).toMatch(/between 100 and 50000/);
  });
});

describe("api wrapper", () => {
  it("returns data from an ok envelope", async () => {
    mockFetch({ "/api/health": { body: { ok: true, data: { status: "ok" } } } });
    await expect(api.get("/health")).resolves.toEqual({ status: "ok" });
  });
  it("throws the backend error message with validation details", async () => {
    mockFetch({ "/api/campaigns": { status: 422, body: { ok: false, error: "Validation failed", details: [{ field: "name", message: "required" }] } } });
    await expect(api.post("/campaigns", {})).rejects.toThrow("Validation failed — name: required");
  });
  it("reports an unreachable backend clearly", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("network"); }));
    await expect(api.get("/health")).rejects.toThrow(/Cannot reach the backend/);
  });
  it("builds query strings without empty values", () => {
    expect(qs({ a: 1, b: "", c: null, d: "x y" })).toBe("?a=1&d=x%20y");
  });
});

describe("pages", () => {
  it("Overview shows a loading state, then an error when the backend fails", async () => {
    mockFetch({ "/api/overview": { status: 500, body: { ok: false, error: "Database unavailable" } } });
    render(<MemoryRouter><Overview /></MemoryRouter>);
    expect(screen.getByRole("status")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Database unavailable"));
  });

  it("Reports shows PDF and ZIP download links for the selected completed campaign", async () => {
    const campaign = { id: 7, code: "CMP-1", name: "Test", kind: "qualification", scenario: "healthy", status: "COMPLETED", qualification_status: "PASS" };
    mockFetch({
      "/api/campaigns?kind=qualification": { body: { ok: true, data: [campaign] } },
      "/api/reports/7/artifacts": { body: { ok: true, data: [{ id: 1, key: "report_pdf", type: "pdf", title: "Report", file_path: "x.pdf", size_bytes: 2048, record_count: null, checksum: "abcdef0123456789" }] } },
    });
    render(<MemoryRouter><CampaignProvider><Reports /></CampaignProvider></MemoryRouter>);
    const pdf = await screen.findByRole("link", { name: /PDF report/ });
    expect(pdf.getAttribute("href")).toBe("/api/reports/7");
    expect(screen.getByRole("link", { name: /All files/ }).getAttribute("href")).toBe("/api/exports/7");
    expect((await screen.findByRole("link", { name: "Download" })).getAttribute("href")).toBe("/api/reports/7/files/report_pdf");
  });
});

describe("plot", () => {
  it("renders a plot container and passes the traces to Plotly", () => {
    render(<Plot data={[{ x: [1, 2], y: [3, 4], type: "scatter" }]} />);
    expect(screen.getByTestId("plot")).toBeTruthy();
    expect(plotCalls[0][0].y).toEqual([3, 4]);
  });
});
