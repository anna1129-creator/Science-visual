"use client";

import { useEffect, useRef, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { charts as api } from "@/lib/api/endpoints";
import { useEditor } from "@/features/editor/state/store";
import type { ChartData, ChartSpec, LegendPosition } from "./chartTypes";
import { useChartSelection } from "./chartStore";
import { applyRelayout, applyRestyle } from "./chartEdits";
import { ChartTools } from "./ChartTools";

const LEGEND: Record<LegendPosition, Record<string, unknown>> = {
  "upper right": { x: 0.99, y: 0.99, xanchor: "right", yanchor: "top" },
  "upper left": { x: 0.01, y: 0.99, xanchor: "left", yanchor: "top" },
  "lower right": { x: 0.99, y: 0.01, xanchor: "right", yanchor: "bottom" },
  "lower left": { x: 0.01, y: 0.01, xanchor: "left", yanchor: "bottom" },
  outside: { x: 1.02, y: 0.5, xanchor: "left", yanchor: "middle" },
};

/** 사양 + 서버 데이터 → Plotly 그림(화면용). 내보내기(matplotlib)와 같은 설정을 쓴다. */
export function plotlyFigure(spec: ChartSpec, data: ChartData) {
  const dark = spec.style.theme === "dark";
  const fg = dark ? "#e6edf3" : "#1f2328";
  const bg = dark ? "#0d1117" : "#ffffff";
  const traces: Record<string, unknown>[] = data.series.map((s) => {
    const err = s.error ? { type: "data", array: s.error, visible: true, color: s.color, thickness: 1 } : undefined;
    if (spec.kind === "histogram") return { type: "histogram", x: s.y, name: s.label, marker: { color: s.color }, nbinsx: spec.style.bins, opacity: 0.85 };
    if (spec.kind === "box") return { type: "box", y: s.y, name: s.label, marker: { color: s.color } };
    if (spec.kind === "bar") return { type: "bar", x: s.x, y: s.y, name: s.label, marker: { color: s.color }, error_y: err };
    return {
      type: "scatter", x: s.x, y: s.y, name: s.label, mode: spec.kind === "line" ? "lines" : "markers",
      line: { color: s.color, width: spec.style.line_width }, marker: { color: s.color, size: spec.style.marker_size }, error_y: err,
    };
  });
  const fit = data.stats.fit;
  if (fit && data.series[0] && (spec.kind === "line" || spec.kind === "scatter")) {
    const xs = data.series[0].x.map(Number);
    const lo = Math.min(...xs);
    const hi = Math.max(...xs);
    traces.push({ type: "scatter", mode: "lines", x: [lo, hi], y: [fit.slope * lo + fit.intercept, fit.slope * hi + fit.intercept],
      name: `y = ${fit.slope.toPrecision(4)}x + ${fit.intercept.toPrecision(4)} (R² = ${fit.r2.toFixed(3)})`, line: { color: fg, dash: "dot", width: 1.2 } });
  }
  const shapes = spec.stats.mean_line && data.stats.mean != null && spec.kind !== "histogram" && spec.kind !== "box"
    ? [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: data.stats.mean, y1: data.stats.mean, line: { color: fg, dash: "dash", width: 1 } }]
    : [];
  const axis = (title: string, log: boolean, range: [number, number] | null) => ({
    title: spec.texts.axis_labels_on ? { text: title } : undefined, type: log ? "log" : undefined, range: range ?? undefined,
    showgrid: spec.style.grid, gridcolor: dark ? "#30363d" : "#e5e7eb", color: fg, zeroline: false,
  });
  const layout: Record<string, unknown> = {
    title: spec.texts.title_on && spec.texts.title ? { text: spec.texts.title } : undefined,
    font: { size: spec.style.font_size, color: fg }, paper_bgcolor: bg, plot_bgcolor: bg,
    xaxis: axis(data.x_label, spec.log_x, spec.x_range), yaxis: axis(data.y_label, spec.log_y, spec.y_range),
    showlegend: spec.texts.legend_on && traces.length > 1, legend: LEGEND[spec.texts.legend_position], shapes,
    margin: { l: 70, r: spec.texts.legend_position === "outside" ? 180 : 24, t: spec.texts.title_on && spec.texts.title ? 56 : 24, b: spec.texts.caption_on ? 90 : 60 },
    annotations: spec.texts.caption_on && spec.texts.caption
      ? [{ text: spec.texts.caption, xref: "paper", yref: "paper", x: 0, y: -0.22, xanchor: "left", showarrow: false, font: { size: spec.style.font_size * 0.8 } }]
      : [],
  };
  return { traces, layout };
}

async function download(href: string, spec: ChartSpec, name: string) {
  const res = await fetch(href, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(spec) });
  if (!res.ok) throw new Error(`${res.status}`);
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

/** 캔버스에서 고친 그래프를 장면에 저장(실행 취소 한 번). AI 제안을 보는 중이면 무시. */
function saveEdit(next: ChartSpec | null) {
  if (!next || useEditor.getState().preview) return;
  useEditor.getState().edit((s) => ({ ...s, charts: (s.charts ?? []).map((c) => (c.id === next.id ? next : c)) }));
}

/** 가운데 칸: 고른 그래프(Plotly) + 변환 기록 + 내보내기(PNG · SVG · PDF · mp4). */
export function ChartView({ projectId }: { projectId: number }) {
  const { t, tError } = useI18n();
  // 말로 고치기 제안이 있으면 그 그래프를 미리 보여 준다(적용 전)
  const chartsInScene = useEditor((s) => s.preview?.scene.charts ?? s.scene.charts ?? []);
  const chartId = useChartSelection((s) => s.chartId);
  const spec = chartsInScene.find((c) => c.id === chartId) ?? chartsInScene[0] ?? null;
  const box = useRef<HTMLDivElement>(null);
  const [data, setData] = useState<ChartData | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const key = JSON.stringify(spec);
  const latest = useRef<ChartSpec | null>(spec);
  latest.current = spec;
  const editing = useEditor((s) => s.preview === null);

  useEffect(() => {
    if (!spec) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      api.data(projectId, spec).then((d) => { if (alive) { setData(d); setError(null); } }, (e) => alive && setError(e));
    }, 250);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [projectId, key]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!spec || !data || !box.current) return;
    const el = box.current;
    const { traces, layout } = plotlyFigure(spec, data);
    // 캔버스에서 바로 고치기: 제목 · 축 이름 · 범례 이름을 눌러 고치고, 범례를 끌고, 끌어서 범위(두 번 누르면 자동). AI 제안을 보는 중엔 끔.
    const config = { displaylogo: false, responsive: true, edits: editing ? { titleText: true, axisTitleText: true, legendPosition: true, legendText: true } : {} };
    void import("plotly.js-dist-min").then(async ({ default: Plotly }) => {
      await Plotly.react(el, traces, layout, config);
      const graph = el as HTMLDivElement & { on?: (ev: string, fn: (...a: unknown[]) => void) => void; removeAllListeners?: (ev: string) => void };
      graph.removeAllListeners?.("plotly_relayout");
      graph.removeAllListeners?.("plotly_restyle");
      graph.on?.("plotly_relayout", (ev) => latest.current && saveEdit(applyRelayout(latest.current, ev as Record<string, unknown>)));
      graph.on?.("plotly_restyle", (ev) => {
        const [update, indices] = ev as [Record<string, unknown>, number[]];
        if (latest.current) saveEdit(applyRestyle(latest.current, update, indices ?? []));
      });
    });
  }, [data, key, editing]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!spec) return <div className="flex h-full items-center justify-center p-4 text-center text-[12px] text-muted">{t("dv.noChart")}</div>;
  const run = (label: string, job: () => Promise<void>) => {
    setBusy(label);
    job().catch(setError).finally(() => setBusy(null));
  };
  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-1 border-b border-line bg-panel px-2 py-1 text-[11px]">
        {(["png", "svg", "pdf"] as const).map((f) => (
          <Button key={f} disabled={busy !== null} onClick={() => run(f, () => download(api.exportUrl(projectId, f), spec, `${spec.texts.title || spec.id}.${f}`))}>
            {busy === f ? t("common.loading") : f.toUpperCase()}
          </Button>
        ))}
        <Button disabled={busy !== null} onClick={() => run("mp4", () => download(api.videoUrl(projectId), spec, `${spec.texts.title || spec.id}.mp4`))}>
          {busy === "mp4" ? t("dv.videoMaking") : t("dv.video")}
        </Button>
        <span className="ml-auto text-muted">{t("dv.exportNote")}</span>
        <span className="w-full text-muted">✎ {t("dv.canvasEditHint")}</span>
      </div>
      <div className="flex min-h-[280px] flex-1">
        {editing ? <ChartTools spec={spec} /> : null}
        <div ref={box} className="min-w-0 flex-1" />
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {data ? (
        <div className="flex flex-wrap gap-x-3 gap-y-0.5 border-t border-line px-2 py-1 text-[11px] text-muted">
          <span className="font-semibold text-ink">{t("dv.log")}</span>
          {data.log.map((s, i) => (
            <span key={i} className="num">
              {s.step === "raw" ? t("dv.logRaw", { rows: s.rows, sha: s.sha256.slice(0, 8) }) : null}
              {s.step === "filter" ? t("dv.logFilter", { column: s.column, op: s.op, value: String(s.value), before: s.rows_before, after: s.rows_after }) : null}
              {s.step === "skip_missing" ? t("dv.logMissing", { series: s.series, rows: s.rows }) : null}
            </span>
          ))}
          {data.warnings.map((w, i) => <span key={`w${i}`} className="text-warn">{t(`issue.${w.code}` as never, w.params as never)}</span>)}
        </div>
      ) : null}
    </div>
  );
}
