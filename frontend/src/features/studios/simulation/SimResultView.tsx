"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { simStudio as api } from "@/lib/api/endpoints";
import { sci, useSimSelection, type SimFrame, type SimRun } from "./simTypes";

function usePlot(data: unknown[] | null, layout: Record<string, unknown>) {
  const ref = useRef<HTMLDivElement>(null);
  const key = JSON.stringify([data, layout]);
  useEffect(() => {
    const el = ref.current;
    if (!el || !data) return;
    void import("plotly.js-dist-min").then(({ default: Plotly }) => Plotly.react(el, data, layout, { displaylogo: false, responsive: true }));
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return ref;
}

const BASE = { margin: { l: 70, r: 20, t: 30, b: 50 }, paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff", font: { size: 12, color: "#1f2328" } };

/** 가운데 '결과' 칸: 고른 계산 결과(계산 결과 표시 · 엔진 · 설정) + 검증 표 + 그림(확산: 농도 지도와 시간 곡선, 성장: R(t) 와 해석해) + 내보내기. */
export function SimResultView({ projectId }: { projectId: number }) {
  const { t, tError } = useI18n();
  const runId = useSimSelection((s) => s.runId);
  const [run, setRun] = useState<SimRun | null>(null);
  const [frame, setFrame] = useState<SimFrame | null>(null);
  const [index, setIndex] = useState(0);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setRun(null);
    setFrame(null);
    setIndex(0);
    if (!runId) return;
    let alive = true;
    const load = async () => {
      const meta = await api.get(projectId, runId);
      if (!alive) return;
      setRun(meta);
      if (meta.status === "running") window.setTimeout(() => void load().catch(setError), 1500);
    };
    load().catch(setError);
    return () => { alive = false; };
  }, [projectId, runId]);

  useEffect(() => {
    if (run?.status !== "done" || run.model !== "diffusion2d") return;
    api.frame(projectId, run.id, index).then(setFrame, setError);
  }, [projectId, run, index]);

  const heat = usePlot(frame ? [{ type: "heatmap", z: frame.c, x: frame.x.map((v) => v * 1e6), y: frame.x.map((v) => v * 1e6), colorscale: "Viridis", zmin: 0, zmax: frame.c_max, colorbar: { title: { text: "c [mol/m³]" } } }] : null,
    { ...BASE, title: { text: frame ? `t = ${frame.time.toExponential(3)} s` : "" }, xaxis: { title: { text: "x [µm]" } }, yaxis: { title: { text: "y [µm]" }, scaleanchor: "x" } });
  const s = run?.series ?? null;
  const lineData = !s ? null : run!.model === "diffusion2d"
    ? [{ type: "scatter", mode: "lines", x: s["time [s]"], y: s["peak c [mol/m^3]"], name: t("sim.series.peak"), line: { color: "#0072B2", width: 2.5 } },
       ...(s["analytic peak [mol/m^3]"] ? [{ type: "scatter", mode: "lines", x: s["time [s]"], y: s["analytic peak [mol/m^3]"], name: t("sim.series.analytic"), line: { color: "#999", dash: "dash" } }] : [])]
    : [{ type: "scatter", mode: "lines", x: s["time [s]"], y: s["radius [m]"].map((v) => v * 1e9), name: t("sim.series.computed"), line: { color: "#0072B2", width: 2.5 } },
       { type: "scatter", mode: "lines", x: s["time [s]"], y: s["analytic radius [m]"].map((v) => v * 1e9), name: t("sim.series.analytic"), line: { color: "#999", dash: "dash" } }];
  const lines = usePlot(lineData, { ...BASE, xaxis: { title: { text: "t [s]" } }, yaxis: { title: { text: run?.model === "sphere_growth" ? "R [nm]" : "c peak [mol/m³]" } }, legend: { x: 0.99, xanchor: "right", y: 0.99 } });

  if (!runId) return <div className="flex h-full items-center justify-center p-4 text-[12px] text-muted">{t("sim.noResult")}</div>;
  if (!run) return <p className="p-3 text-muted">{t("common.loading")}</p>;
  return (
    <div className="flex flex-col gap-2 p-2 text-[12px]">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="ok">{t("sim.computedBadge")}</Badge>
        <span className="font-semibold">{t(`sim.model.${run.model}` as never)}</span>
        <span className="text-[11px] text-muted">{run.engine}</span>
        {run.status === "done" ? (
          <span className="ml-auto flex gap-1">
            <a className="rounded border border-line px-2 py-1 text-accent hover:underline" href={api.videoUrl(projectId, run.id)} download>{t("sim.video")}</a>
            <a className="rounded border border-line px-2 py-1 text-accent hover:underline" href={api.csvUrl(projectId, run.id)} download>CSV</a>
            <Button variant="ghost" onClick={() => void api.remove(projectId, run.id).then(() => setRun(null), setError)}>{t("common.delete")}</Button>
          </span>
        ) : null}
      </div>
      {run.status === "running" ? <Notice tone="info">{t("sim.running", { pct: Math.round(run.progress * 100) })}</Notice> : null}
      {run.status === "failed" && run.error ? <Notice tone="error">{t(`issue.${run.error.code}` as never, run.error.params as never)}</Notice> : null}
      {run.checks ? (
        <table className="w-full max-w-xl text-[11px]">
          <thead><tr className="text-left text-muted"><th>{t("sim.checkName")}</th><th>{t("sim.checkValue")}</th><th>{t("sim.checkLimit")}</th><th /></tr></thead>
          <tbody>
            {run.checks.map((c) => (
              <tr key={c.check} className="border-t border-line">
                <td>{t(`sim.checks.${c.check}` as never)}</td>
                <td className="num">{sci(c.value)}</td>
                <td className="num">≤ {sci(c.limit)}</td>
                <td>{c.passed ? <Badge tone="ok">✓</Badge> : <Badge tone="err">✗</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {run.warnings?.map((w, i) => <div key={i} className="text-warn">{t(`issue.${w.code}` as never, w.params as never)}</div>)}
      {run.summary ? <div className="num text-[11px] text-muted">{Object.entries(run.summary).map(([k, v]) => `${k} = ${sci(v)}`).join(" · ")}</div> : null}
      {run.status === "done" && run.model === "diffusion2d" ? (
        <div className="flex flex-col gap-1">
          <div ref={heat} className="h-[380px] w-full max-w-2xl" />
          {frame ? (
            <input type="range" aria-label={t("sim.frame")} min={0} max={frame.count - 1} value={index} onChange={(e) => setIndex(Number(e.target.value))} className="w-full max-w-2xl" />
          ) : null}
        </div>
      ) : null}
      {run.status === "done" ? <div ref={lines} className="h-[300px] w-full max-w-2xl" /> : null}
      <p className="text-[11px] text-muted">{t("sim.honest")}</p>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </div>
  );
}
