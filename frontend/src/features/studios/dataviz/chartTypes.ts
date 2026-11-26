/** 데이터 시각화 스튜디오의 표 · 그래프 사양(서버 app/charts/schema.py 와 같은 모양). */

export type ChartKind = "line" | "scatter" | "bar" | "histogram" | "box";
export const CHART_KINDS: ChartKind[] = ["line", "scatter", "bar", "histogram", "box"];
export type FilterOp = ">" | ">=" | "<" | "<=" | "==" | "!=";
export const FILTER_OPS: FilterOp[] = [">", ">=", "<", "<=", "==", "!="];
export type LegendPosition = "upper right" | "upper left" | "lower right" | "lower left" | "outside";

/** 색맹에도 구분되는 Okabe–Ito 8색(고정 순서, 돌려 쓰지 않음). */
export const SERIES_COLORS = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#000000"];

export interface TableColumn {
  key: string;
  name: string;
  unit: string | null;
  dtype: "number" | "text";
  missing: number;
  min?: number;
  max?: number;
  mean?: number;
  outliers?: number;
}

export interface TableMeta {
  id: string;
  file: string;
  ext: string;
  sha256: string;
  rows: number;
  columns: TableColumn[];
  created_at: string;
  preview?: (number | string | null)[][];
}

export interface ChartSeries { y: string; label: string; color: string; error: string | null; visible: boolean }
export interface ChartFilter { column: string; op: FilterOp; value: number | string }
export interface ChartTexts {
  title: string; title_on: boolean; x_label: string; y_label: string; axis_labels_on: boolean;
  legend_on: boolean; legend_position: LegendPosition; caption: string; caption_on: boolean;
}
export interface ChartStyle { theme: "light" | "dark"; font_size: number; grid: boolean; line_width: number; marker_size: number; bins: number }
export interface ChartSpec {
  id: string;
  table_id: string;
  kind: ChartKind;
  x: string | null;
  series: ChartSeries[];
  x_range: [number, number] | null;
  y_range: [number, number] | null;
  log_x: boolean;
  log_y: boolean;
  filters: ChartFilter[];
  texts: ChartTexts;
  style: ChartStyle;
  stats: { mean_line: boolean; fit: "none" | "linear" };
  animate: { enabled: boolean; seconds: number };
}

export interface ChartData {
  series: { label: string; color: string; x: (number | string)[]; y: (number | string | null)[]; error: number[] | null; y_key: string }[];
  log: ({ step: "raw"; rows: number; sha256: string } | { step: "filter"; column: string; op: string; value: number | string; rows_before: number; rows_after: number } | { step: "skip_missing"; series: string; rows: number })[];
  warnings: { code: string; params: Record<string, unknown> }[];
  stats: { mean?: number | null; fit?: { slope: number; intercept: number; r2: number; n: number } | null };
  x_label: string;
  y_label: string;
}

export function newChart(table: TableMeta, index: number): ChartSpec {
  const nums = table.columns.filter((c) => c.dtype === "number");
  const x = nums[0]?.key ?? table.columns[0]?.key ?? null;
  const y = nums.find((c) => c.key !== x)?.key;
  return {
    id: `chart_${Date.now().toString(36)}`,
    table_id: table.id,
    kind: "line",
    x,
    series: y ? [{ y, label: "", color: SERIES_COLORS[0], error: null, visible: true }] : [],
    x_range: null,
    y_range: null,
    log_x: false,
    log_y: false,
    filters: [],
    texts: { title: `${table.file} (${index + 1})`, title_on: true, x_label: "", y_label: "", axis_labels_on: true, legend_on: true, legend_position: "upper right", caption: "", caption_on: false },
    style: { theme: "light", font_size: 12, grid: true, line_width: 2, marker_size: 6, bins: 30 },
    stats: { mean_line: false, fit: "none" },
    animate: { enabled: false, seconds: 6 },
  };
}
