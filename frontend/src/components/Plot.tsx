import { useEffect, useRef } from "react";
// @ts-ignore - the minified Plotly bundle ships without TypeScript types
import Plotly from "plotly.js-basic-dist-min";

/** Thin Plotly wrapper with the dark engineering theme. `data` and `layout` follow Plotly's own format. */
export default function Plot({ data, layout = {}, height = 300 }: { data: any[]; layout?: any; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const base = {
      height,
      margin: { l: 60, r: 20, t: layout.title ? 36 : 12, b: 44 },
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "#0b1426",
      font: { color: "#cbd5e1", size: 11 },
      legend: { orientation: "h", y: -0.25 },
      ...layout,
      xaxis: { gridcolor: "#1e2d4a", zerolinecolor: "#334155", ...(layout.xaxis ?? {}) },
      yaxis: { gridcolor: "#1e2d4a", zerolinecolor: "#334155", ...(layout.yaxis ?? {}) },
    };
    Plotly.react(ref.current, data, base, { displaylogo: false, responsive: true });
  }, [data, layout, height]);

  useEffect(() => {
    const el = ref.current;
    return () => {
      if (el) Plotly.purge(el);
    };
  }, []);

  return <div ref={ref} data-testid="plot" />;
}
