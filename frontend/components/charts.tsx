"use client";
import { useEffect, useRef } from "react";
import { AreaSeries, ColorType, createChart, LineSeries, type IChartApi, type UTCTimestamp } from "lightweight-charts";
import type { Json } from "@/lib/api";

const baseOpts = {
  layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#8a8aa6", fontFamily: "Consolas, monospace", fontSize: 11 },
  grid: { vertLines: { color: "rgba(168,85,247,0.06)" }, horzLines: { color: "rgba(168,85,247,0.06)" } },
  rightPriceScale: { borderColor: "#26263a" },
  timeScale: { borderColor: "#26263a", timeVisible: true },
  crosshair: { vertLine: { color: "#a855f7" }, horzLine: { color: "#a855f7" } },
  autoSize: true,
};

export interface LineSpec {
  name: string;
  color: string;
  points: [number, number][]; // [ms, value]
  area?: boolean;
  width?: number;
}

function toData(points: [number, number][]) {
  const out: { time: UTCTimestamp; value: number }[] = [];
  let last = -1;
  for (const [ms, v] of points) {
    const t = Math.floor(ms / 1000);
    if (t > last && v != null && Number.isFinite(v)) {
      out.push({ time: t as UTCTimestamp, value: v });
      last = t;
    }
  }
  return out;
}

/** Interactive time-series chart (TradingView Lightweight Charts). Wheel = zoom, drag = pan. */
export function TimeChart({ lines, height = 260 }: { lines: LineSpec[]; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = createChart(ref.current, baseOpts);
    chartRef.current = chart;
    for (const l of lines) {
      if (l.area) {
        const s = chart.addSeries(AreaSeries, {
          lineColor: l.color, topColor: `${l.color}55`, bottomColor: `${l.color}05`, lineWidth: 2, priceLineVisible: false,
        });
        s.setData(toData(l.points));
      } else {
        const s = chart.addSeries(LineSeries, { color: l.color, lineWidth: (l.width ?? 2) as 1 | 2 | 3 | 4, priceLineVisible: false });
        s.setData(toData(l.points));
      }
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [lines]);
  return (
    <div className="relative" style={{ height }}>
      <div ref={ref} className="absolute inset-0" />
      <div className="absolute left-2 top-1 flex gap-3 text-[10px] pointer-events-none">
        {lines.map((l) => (
          <span key={l.name} className="flex items-center gap-1 text-zinc-400">
            <span className="h-0.5 w-3" style={{ background: l.color }} /> {l.name}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Plotly wrapper, loaded client-side only. */
export function PlotlyView({ data, layout, height = 480 }: { data: Json[]; layout: Json; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let disposed = false;
    let Plotly: Json;
    (async () => {
      Plotly = (await import("plotly.js-dist-min")).default;
      if (disposed || !ref.current) return;
      Plotly.react(ref.current, data, {
        paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { color: "#a1a1bb", family: "Consolas, monospace", size: 11 },
        margin: { l: 0, r: 0, t: 0, b: 0 }, showlegend: true, legend: { x: 0, y: 1, bgcolor: "rgba(10,10,16,0.6)" }, ...layout,
      }, { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["toImage"] });
    })();
    return () => {
      disposed = true;
      if (Plotly && ref.current) Plotly.purge(ref.current);
    };
  }, [data, layout]);
  return <div ref={ref} style={{ height, width: "100%" }} />;
}
