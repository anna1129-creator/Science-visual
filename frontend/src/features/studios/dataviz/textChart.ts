import { newChart, SERIES_COLORS, type ChartSpec, type TableMeta } from "./chartTypes";

/** 글 → 표 · 그래프 결과(서버가 원문과 대조한 뒤) → CSV · 그래프 사양. */
export interface TextCell { value: number | string; quote: string; page: number | null; verified: boolean; verified_page: number | null; reason: string | null }
export interface TextColumn { key: string; name: string; unit: string | null; kind: "number" | "text" }
export interface TextChartResult {
  columns: TextColumn[];
  rows: { cells: Record<string, TextCell> }[];
  chart: { kind: ChartSpec["kind"]; x: string | null; y: string[]; title: string };
  notes: string;
  counts: { cells: number; verified: number };
}

const csvField = (v: string) => (/[",\n\r]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);

/** 확인된 값만 담은 CSV(열 이름 [단위]). 확인 안 된 칸은 비움, 확인된 값이 없는 줄은 뺌. */
export function verifiedCsv(result: TextChartResult): { csv: string; rows: number } {
  const header = result.columns.map((c) => csvField(c.unit ? `${c.name} [${c.unit}]` : c.name));
  const lines = result.rows
    .map((r) => result.columns.map((c) => (r.cells[c.key]?.verified ? String(r.cells[c.key].value) : "")))
    .filter((cells) => cells.some((v) => v !== ""))
    .map((cells) => cells.map(csvField).join(","));
  return { csv: [header.join(","), ...lines].join("\n") + "\n", rows: lines.length };
}

/** AI 가 추천한 그래프를 올린 표의 열(같은 순서)에 맞춘다. */
export function chartFromSuggestion(table: TableMeta, result: TextChartResult, index: number): ChartSpec {
  const chart = newChart(table, index);
  const keyOf = (k: string | null) => (k === null ? null : table.columns[result.columns.findIndex((c) => c.key === k)]?.key ?? null);
  const x = keyOf(result.chart.x) ?? chart.x;
  const ys = result.chart.y.map(keyOf).filter((k): k is string => Boolean(k) && k !== x);
  return {
    ...chart,
    kind: result.chart.kind,
    x,
    series: ys.length ? ys.map((y, i) => ({ y, label: "", color: SERIES_COLORS[i % SERIES_COLORS.length], error: null, visible: true })) : chart.series,
    texts: { ...chart.texts, title: result.chart.title || chart.texts.title },
  };
}
