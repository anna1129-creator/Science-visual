"use client";

import type { ReactNode } from "react";
import { useEditor } from "@/features/editor/state/store";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { ChartKind, ChartSpec } from "./chartTypes";

const ICON: Record<string, ReactNode> = {
  line: <path d="M3 18l5-6 4 3 4-7 5 4" />,
  scatter: <><circle cx="6" cy="16" r="1.6" /><circle cx="10" cy="10" r="1.6" /><circle cx="15" cy="13" r="1.6" /><circle cx="19" cy="6" r="1.6" /></>,
  bar: <path d="M5 20V11M10 20V6M15 20v-9M20 20V9" strokeWidth="3" />,
  histogram: <path d="M3 20v-4h4v-6h4v-6h4v8h4v8z" />,
  box: <><path d="M12 3v4M12 17v4M9 3h6M9 21h6" /><rect x="6" y="7" width="12" height="10" /><path d="M6 12h12" /></>,
  logx: <><path d="M3 20h18" /><text x="5" y="15" fontSize="9" fill="currentColor" stroke="none">log</text><path d="M18 17l3 3-3 3" /></>,
  logy: <><path d="M4 3v18" /><text x="7" y="15" fontSize="9" fill="currentColor" stroke="none">log</text><path d="M1 6l3-3 3 3" /></>,
  grid: <path d="M4 4h16v16H4zM4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16" />,
  legend: <><rect x="3" y="5" width="18" height="14" rx="1.5" /><path d="M6 10h3M6 14h3" strokeWidth="2.5" /><path d="M11 10h7M11 14h7" /></>,
  fit: <><circle cx="6" cy="16" r="1.4" /><circle cx="12" cy="11" r="1.4" /><circle cx="17" cy="9" r="1.4" /><path d="M3 19L21 5" strokeDasharray="3 2" /></>,
  mean: <><path d="M3 12h18" strokeDasharray="4 2" /><path d="M5 18l4-9 4 6 4-10 3 6" /></>,
  theme: <><circle cx="12" cy="12" r="7" /><path d="M12 5a7 7 0 000 14z" fill="currentColor" /></>,
};

function Tool({ icon, label, active, onClick }: { icon: string; label: string; active?: boolean; onClick: () => void }) {
  return (
    <button type="button" aria-label={label} title={label} aria-pressed={active} onClick={onClick}
      className={`flex h-8 w-8 items-center justify-center rounded ${active ? "bg-accent/25 text-ink ring-1 ring-accent" : "text-muted hover:bg-panel-2 hover:text-ink"}`}>
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{ICON[icon]}</svg>
    </button>
  );
}

const KINDS: ChartKind[] = ["line", "scatter", "bar", "histogram", "box"];

/** 그래프 도구판(왼쪽 아이콘 막대, 그림 편집기처럼): 종류 · 로그 축 · 격자 · 범례 · 직선 맞춤 · 평균선 · 테마. 한 번 누름 = 실행 취소 한 번. */
export function ChartTools({ spec }: { spec: ChartSpec }) {
  const { t } = useI18n();
  const edit = useEditor((s) => s.edit);
  const set = (change: (c: ChartSpec) => ChartSpec) =>
    edit((s) => ({ ...s, charts: (s.charts ?? []).map((c) => (c.id === spec.id ? change(c) : c)) }));
  const xy = spec.kind === "line" || spec.kind === "scatter";
  return (
    <aside className="flex w-11 shrink-0 flex-col items-center gap-0.5 overflow-y-auto border-r border-line bg-panel py-1.5" aria-label={t("dv.tools")}>
      {KINDS.map((k) => (
        <Tool key={k} icon={k} label={`${t("dv.kind")}: ${t(`dv.kind.${k}` as MessageKey)}`} active={spec.kind === k} onClick={() => set((c) => ({ ...c, kind: k }))} />
      ))}
      <span className="my-1 h-px w-6 bg-line" />
      <Tool icon="logx" label={t("dv.toolLogX")} active={spec.log_x} onClick={() => set((c) => ({ ...c, log_x: !c.log_x, x_range: null }))} />
      <Tool icon="logy" label={t("dv.toolLogY")} active={spec.log_y} onClick={() => set((c) => ({ ...c, log_y: !c.log_y, y_range: null }))} />
      <Tool icon="grid" label={t("dv.grid")} active={spec.style.grid} onClick={() => set((c) => ({ ...c, style: { ...c.style, grid: !c.style.grid } }))} />
      <Tool icon="legend" label={t("dv.legendOn")} active={spec.texts.legend_on} onClick={() => set((c) => ({ ...c, texts: { ...c.texts, legend_on: !c.texts.legend_on } }))} />
      <span className="my-1 h-px w-6 bg-line" />
      {xy ? <Tool icon="fit" label={t("dv.linearFit")} active={spec.stats.fit === "linear"}
        onClick={() => set((c) => ({ ...c, stats: { ...c.stats, fit: c.stats.fit === "linear" ? "none" : "linear" } }))} /> : null}
      <Tool icon="mean" label={t("dv.meanLine")} active={spec.stats.mean_line} onClick={() => set((c) => ({ ...c, stats: { ...c.stats, mean_line: !c.stats.mean_line } }))} />
      <Tool icon="theme" label={`${t("dv.light")} / ${t("dv.dark")}`} active={spec.style.theme === "dark"}
        onClick={() => set((c) => ({ ...c, style: { ...c.style, theme: c.style.theme === "dark" ? "light" : "dark" } }))} />
    </aside>
  );
}
