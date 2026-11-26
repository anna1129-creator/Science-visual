"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Badge, Button, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { tables as tableApi } from "@/lib/api/endpoints";
import { AiTaskButton } from "@/features/costs/AiTaskButton";
import { editorGate } from "@/features/costs/policyGate";
import { useEditor } from "@/features/editor/state/store";
import { CHART_KINDS, FILTER_OPS, SERIES_COLORS, newChart, type ChartKind, type ChartSpec, type FilterOp, type LegendPosition, type TableMeta } from "./chartTypes";
import { useChartSelection } from "./chartStore";

const POSITIONS: LegendPosition[] = ["upper right", "upper left", "lower right", "lower left", "outside"];

function Part({ title, children, open = true }: { title: string; children: ReactNode; open?: boolean }) {
  return (
    <details open={open} className="border-b border-line">
      <summary className="cursor-pointer px-2 py-1.5 text-[12px] font-semibold">{title}</summary>
      <div className="flex flex-col gap-1 px-2 pb-2">{children}</div>
    </details>
  );
}

const num = (v: string) => (v.trim() === "" ? null : Number(v));

/** 오른쪽 '그래프' 칸: 고른 그래프의 종류 · 축 · 시리즈 · 오차 막대 · 범위 · 거르기 · 통계 · 글자 · 스타일 · 영상 · AI 추천. */
export function ChartEditor({ projectId }: { projectId: number }) {
  const { t } = useI18n();
  const all = useEditor((s) => s.scene.charts ?? []);
  const edit = useEditor((s) => s.edit);
  const { chartId, setChart, tableId } = useChartSelection();
  const spec = all.find((c) => c.id === chartId) ?? all[0] ?? null;
  const [table, setTableMeta] = useState<TableMeta | null>(null);
  const [ai, setAi] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    if (!spec) return setTableMeta(null);
    tableApi.get(projectId, spec.table_id).then(setTableMeta, () => setTableMeta(null));
  }, [projectId, spec?.table_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const change = (patch: Partial<ChartSpec> | ((c: ChartSpec) => ChartSpec)) =>
    spec && edit((s) => ({ ...s, charts: (s.charts ?? []).map((c) => (c.id === spec.id ? (typeof patch === "function" ? patch(c) : { ...c, ...patch }) : c)) }));
  const add = async () => {
    const id = tableId ?? spec?.table_id;
    if (!id) return;
    const meta = await tableApi.get(projectId, id);
    const chart = newChart(meta, all.length);
    edit((s) => ({ ...s, charts: [...(s.charts ?? []), chart] }));
    setChart(chart.id);
  };

  const columns = table?.columns ?? [];
  const numeric = columns.filter((c) => c.dtype === "number");
  const colOptions = (list = columns) => list.map((c) => <option key={c.key} value={c.key}>{c.unit ? `${c.name} [${c.unit}]` : c.name}</option>);

  return (
    <div className="text-[12px]">
      <div className="flex flex-wrap items-center gap-1 border-b border-line p-2">
        <Select value={spec?.id ?? ""} onChange={(e) => setChart(e.target.value || null)}>
          {all.length === 0 ? <option value="">{t("dv.noChartShort")}</option> : null}
          {all.map((c) => <option key={c.id} value={c.id}>{c.texts.title || c.id}</option>)}
        </Select>
        <Button disabled={!tableId && !spec} onClick={() => void add()}>{t("dv.newChart")}</Button>
        {spec ? <Button variant="ghost" onClick={() => { edit((s) => ({ ...s, charts: (s.charts ?? []).filter((c) => c.id !== spec.id) })); setChart(null); }}>{t("common.delete")}</Button> : null}
      </div>
      {!spec ? <p className="p-2 text-muted">{t("dv.noChart")}</p> : (
        <>
          <Part title={t("dv.kind")}>
            <div className="flex flex-wrap gap-1">
              {CHART_KINDS.map((k: ChartKind) => (
                <Button key={k} variant={spec.kind === k ? "primary" : "default"} onClick={() => change({ kind: k })}>{t(`dv.kind.${k}`)}</Button>
              ))}
            </div>
          </Part>
          <Part title={t("dv.axesSeries")}>
            <label className="flex items-center gap-1"><span className="w-10 text-muted">X</span>
              <Select value={spec.x ?? ""} onChange={(e) => change({ x: e.target.value || null })}>
                <option value="">{t("dv.rowNumber")}</option>
                {colOptions()}
              </Select>
            </label>
            {spec.series.map((s, i) => (
              <div key={i} className="flex flex-col gap-1 rounded border border-line p-1.5">
                <div className="flex items-center gap-1">
                  <input type="checkbox" aria-label={t("dv.seriesVisible")} checked={s.visible} onChange={(e) => change((c) => ({ ...c, series: c.series.map((x, k) => (k === i ? { ...x, visible: e.target.checked } : x)) }))} />
                  <Select value={s.y} onChange={(e) => change((c) => ({ ...c, series: c.series.map((x, k) => (k === i ? { ...x, y: e.target.value } : x)) }))}>{colOptions(numeric.length ? numeric : columns)}</Select>
                  <button type="button" className="ml-auto text-[11px] text-muted hover:text-err" onClick={() => change((c) => ({ ...c, series: c.series.filter((_, k) => k !== i) }))}>{t("timeline.captionRemove")}</button>
                </div>
                <TextInput placeholder={t("dv.seriesLabel")} value={s.label} maxLength={120} onChange={(e) => change((c) => ({ ...c, series: c.series.map((x, k) => (k === i ? { ...x, label: e.target.value } : x)) }))} />
                <div className="flex flex-wrap items-center gap-1">
                  {SERIES_COLORS.map((col) => (
                    <button key={col} type="button" aria-label={col} title={col} className={`h-4 w-4 rounded border ${s.color.toLowerCase() === col.toLowerCase() ? "ring-2 ring-accent" : "border-line"}`} style={{ background: col }}
                      onClick={() => change((c) => ({ ...c, series: c.series.map((x, k) => (k === i ? { ...x, color: col } : x)) }))} />
                  ))}
                  <input type="color" aria-label={t("style.colors")} value={s.color} className="h-5 w-7" onChange={(e) => change((c) => ({ ...c, series: c.series.map((x, k) => (k === i ? { ...x, color: e.target.value } : x)) }))} />
                </div>
                <label className="flex items-center gap-1"><span className="text-muted">{t("dv.errorBar")}</span>
                  <Select value={s.error ?? ""} onChange={(e) => change((c) => ({ ...c, series: c.series.map((x, k) => (k === i ? { ...x, error: e.target.value || null } : x)) }))}>
                    <option value="">{t("dv.none")}</option>
                    {colOptions(numeric)}
                  </Select>
                </label>
              </div>
            ))}
            <Button disabled={!numeric.length || spec.series.length >= 12} onClick={() => change((c) => ({ ...c, series: [...c.series, { y: (numeric.find((n) => !c.series.some((s) => s.y === n.key)) ?? numeric[0]).key, label: "", color: SERIES_COLORS[c.series.length % SERIES_COLORS.length], error: null, visible: true }] }))}>
              {t("dv.addSeries")}
            </Button>
          </Part>
          <Part title={t("dv.ranges")} open={false}>
            {(["x", "y"] as const).map((ax) => {
              const range = ax === "x" ? spec.x_range : spec.y_range;
              const set = (r: [number, number] | null) => change(ax === "x" ? { x_range: r } : { y_range: r });
              return (
                <div key={ax} className="flex items-center gap-1">
                  <span className="w-4 text-muted">{ax.toUpperCase()}</span>
                  <TextInput aria-label={`${ax} min`} placeholder={t("dv.auto")} defaultValue={range?.[0] ?? ""} onBlur={(e) => { const lo = num(e.target.value); set(lo === null ? null : [lo, range?.[1] ?? lo + 1]); }} />
                  <TextInput aria-label={`${ax} max`} placeholder={t("dv.auto")} defaultValue={range?.[1] ?? ""} onBlur={(e) => { const hi = num(e.target.value); set(hi === null || !range ? null : [range[0], hi]); }} />
                  <Toggle label="log" checked={ax === "x" ? spec.log_x : spec.log_y} onChange={(v) => change(ax === "x" ? { log_x: v } : { log_y: v })} />
                </div>
              );
            })}
          </Part>
          <Part title={t("dv.filters")} open={false}>
            {spec.filters.map((f, i) => (
              <div key={i} className="flex items-center gap-1">
                <Select value={f.column} onChange={(e) => change((c) => ({ ...c, filters: c.filters.map((x, k) => (k === i ? { ...x, column: e.target.value } : x)) }))}>{colOptions()}</Select>
                <Select value={f.op} onChange={(e) => change((c) => ({ ...c, filters: c.filters.map((x, k) => (k === i ? { ...x, op: e.target.value as FilterOp } : x)) }))}>
                  {FILTER_OPS.map((o) => <option key={o} value={o}>{o}</option>)}
                </Select>
                <TextInput aria-label={t("dv.filterValue")} defaultValue={String(f.value)} onBlur={(e) => change((c) => ({ ...c, filters: c.filters.map((x, k) => (k === i ? { ...x, value: isNaN(Number(e.target.value)) ? e.target.value : Number(e.target.value) } : x)) }))} />
                <button type="button" className="text-[11px] text-muted hover:text-err" onClick={() => change((c) => ({ ...c, filters: c.filters.filter((_, k) => k !== i) }))}>{t("timeline.captionRemove")}</button>
              </div>
            ))}
            <Button disabled={!columns.length} onClick={() => change((c) => ({ ...c, filters: [...c.filters, { column: columns[0].key, op: ">=", value: 0 }] }))}>{t("dv.addFilter")}</Button>
            <p className="text-[11px] text-muted">{t("dv.filterNote")}</p>
          </Part>
          <Part title={t("dv.stats")} open={false}>
            <Toggle label={t("dv.meanLine")} checked={spec.stats.mean_line} onChange={(v) => change((c) => ({ ...c, stats: { ...c.stats, mean_line: v } }))} />
            <Toggle label={t("dv.linearFit")} checked={spec.stats.fit === "linear"} onChange={(v) => change((c) => ({ ...c, stats: { ...c.stats, fit: v ? "linear" : "none" } }))} />
          </Part>
          <Part title={t("style.texts")}>
            <div className="flex items-center gap-1">
              <input type="checkbox" aria-label={t("dv.titleOn")} checked={spec.texts.title_on} onChange={(e) => change((c) => ({ ...c, texts: { ...c.texts, title_on: e.target.checked } }))} />
              <TextInput placeholder={t("dv.titleText")} value={spec.texts.title} maxLength={200} onChange={(e) => change((c) => ({ ...c, texts: { ...c.texts, title: e.target.value } }))} />
            </div>
            <Toggle label={t("dv.axisLabelsOn")} checked={spec.texts.axis_labels_on} onChange={(v) => change((c) => ({ ...c, texts: { ...c.texts, axis_labels_on: v } }))} />
            <TextInput placeholder={t("dv.xLabel")} value={spec.texts.x_label} maxLength={200} onChange={(e) => change((c) => ({ ...c, texts: { ...c.texts, x_label: e.target.value } }))} />
            <TextInput placeholder={t("dv.yLabel")} value={spec.texts.y_label} maxLength={200} onChange={(e) => change((c) => ({ ...c, texts: { ...c.texts, y_label: e.target.value } }))} />
            <div className="flex items-center gap-1">
              <Toggle label={t("dv.legendOn")} checked={spec.texts.legend_on} onChange={(v) => change((c) => ({ ...c, texts: { ...c.texts, legend_on: v } }))} />
              <Select value={spec.texts.legend_position} onChange={(e) => change((c) => ({ ...c, texts: { ...c.texts, legend_position: e.target.value as LegendPosition } }))}>
                {POSITIONS.map((p) => <option key={p} value={p}>{t(`dv.pos.${p.replace(" ", "_")}` as never)}</option>)}
              </Select>
            </div>
            <div className="flex items-center gap-1">
              <input type="checkbox" aria-label={t("dv.captionOn")} checked={spec.texts.caption_on} onChange={(e) => change((c) => ({ ...c, texts: { ...c.texts, caption_on: e.target.checked } }))} />
              <TextInput placeholder={t("dv.captionText")} value={spec.texts.caption} maxLength={400} onChange={(e) => change((c) => ({ ...c, texts: { ...c.texts, caption: e.target.value } }))} />
            </div>
          </Part>
          <Part title={t("dv.style")} open={false}>
            <div className="flex flex-wrap gap-1">
              <Button variant={spec.style.theme === "light" ? "primary" : "default"} onClick={() => change((c) => ({ ...c, style: { ...c.style, theme: "light" } }))}>{t("dv.light")}</Button>
              <Button variant={spec.style.theme === "dark" ? "primary" : "default"} onClick={() => change((c) => ({ ...c, style: { ...c.style, theme: "dark" } }))}>{t("dv.dark")}</Button>
              <Toggle label={t("dv.grid")} checked={spec.style.grid} onChange={(v) => change((c) => ({ ...c, style: { ...c.style, grid: v } }))} />
            </div>
            {(["font_size", "line_width", "marker_size", "bins"] as const).map((k) => (
              <label key={k} className="flex items-center gap-1"><span className="w-24 text-muted">{t(`dv.${k}`)}</span>
                <TextInput type="number" defaultValue={spec.style[k]} onBlur={(e) => { const v = Number(e.target.value); if (v > 0) change((c) => ({ ...c, style: { ...c.style, [k]: k === "bins" ? Math.round(v) : v } })); }} />
              </label>
            ))}
            <label className="flex items-center gap-1"><span className="w-24 text-muted">{t("dv.videoSeconds")}</span>
              <TextInput type="number" defaultValue={spec.animate.seconds} onBlur={(e) => { const v = Number(e.target.value); if (v >= 1 && v <= 120) change((c) => ({ ...c, animate: { ...c.animate, seconds: v } })); }} />
            </label>
          </Part>
          <Part title={t("dv.ai")} open={false}>
            <p className="text-[11px] text-muted">{t("dv.aiNote")}</p>
            {table ? (
              <AiTaskButton projectId={async () => projectId} task="data_columns" label={t("dv.aiButton")}
                payload={{ file: table.file, columns: table.columns, sample: (table.preview ?? []).slice(0, 5) }}
                gateFor={() => editorGate("ai_text_assist")} onResult={setAi} />
            ) : null}
            {ai ? (
              <div className="flex flex-col gap-1 text-[11px]">
                {((ai.columns as { key: string; meaning: string; kind: string; needs_confirmation: boolean }[]) ?? []).map((c) => (
                  <div key={c.key}><b>{c.key}</b>: {c.meaning} <Badge tone={c.needs_confirmation ? "warn" : "info"}>{c.needs_confirmation ? t("dv.confirm") : c.kind}</Badge></div>
                ))}
                {((ai.recommendations as { kind: ChartKind; x: string | null; y: string[]; error: string | null; reason: string }[]) ?? []).map((r, i) => (
                  <div key={i} className="flex items-center gap-1">
                    <span>{t(`dv.kind.${r.kind}`)} · {r.reason}</span>
                    <Button className="ml-auto" onClick={() => change((c) => ({
                      ...c, kind: r.kind, x: columns.some((col) => col.key === r.x) ? r.x : c.x,
                      series: r.y.filter((y) => columns.some((col) => col.key === y)).map((y, k) => ({ y, label: "", color: SERIES_COLORS[k % SERIES_COLORS.length], error: k === 0 && r.error && columns.some((col) => col.key === r.error) ? r.error : null, visible: true })),
                    }))}>{t("dv.apply")}</Button>
                  </div>
                ))}
                {((ai.suspicious as { key: string; problem: string }[]) ?? []).map((s, i) => <div key={`s${i}`} className="text-warn">⚠ {s.key}: {s.problem}</div>)}
              </div>
            ) : null}
          </Part>
        </>
      )}
    </div>
  );
}
