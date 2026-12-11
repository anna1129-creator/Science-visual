import type { ChartSpec, LegendPosition } from "./chartTypes";

type Ev = Record<string, unknown>;

/** Plotly 의 축 범위(로그 축이면 10 의 지수)를 값으로. */
const toValue = (v: unknown, log: boolean) => (typeof v === "number" ? (log ? 10 ** v : v) : Number.NaN);

function range(ev: Ev, axis: "xaxis" | "yaxis", log: boolean): [number, number] | null | undefined {
  if (ev[`${axis}.autorange`] === true) return null;
  const pair = Array.isArray(ev[`${axis}.range`]) ? (ev[`${axis}.range`] as unknown[]) : [ev[`${axis}.range[0]`], ev[`${axis}.range[1]`]];
  const [a, b] = pair.map((v) => toValue(v, log));
  if (!Number.isFinite(a) || !Number.isFinite(b) || a === b) return undefined;
  return [Number(Math.min(a, b).toPrecision(6)), Number(Math.max(a, b).toPrecision(6))];
}

/** 끌어 놓은 범례 자리 → 가장 가까운 정해진 자리(오른쪽 밖이면 outside). */
export function nearestLegend(x: number, y: number): LegendPosition {
  if (x > 1.0) return "outside";
  return `${y >= 0.5 ? "upper" : "lower"} ${x >= 0.5 ? "right" : "left"}` as LegendPosition;
}

/**
 * 그래프 캔버스에서 바로 고친 것(Plotly relayout: 제목 · 축 이름 글, 끌어서 확대한 범위, 두 번 눌러 자동, 범례 끌기)을 사양으로.
 * 바뀐 게 없으면 null.
 */
export function applyRelayout(spec: ChartSpec, ev: Ev): ChartSpec | null {
  const texts = { ...spec.texts };
  let next: ChartSpec = spec;
  let changed = false;
  if (typeof ev["title.text"] === "string") {
    texts.title = (ev["title.text"] as string).slice(0, 200);
    texts.title_on = texts.title.length > 0;
    changed = true;
  }
  if (typeof ev["xaxis.title.text"] === "string") {
    texts.x_label = (ev["xaxis.title.text"] as string).slice(0, 200);
    changed = true;
  }
  if (typeof ev["yaxis.title.text"] === "string") {
    texts.y_label = (ev["yaxis.title.text"] as string).slice(0, 200);
    changed = true;
  }
  if (typeof ev["legend.x"] === "number" && typeof ev["legend.y"] === "number") {
    texts.legend_position = nearestLegend(ev["legend.x"] as number, ev["legend.y"] as number);
    changed = true;
  }
  next = { ...next, texts };
  // 막대 · 상자 그림의 가로축은 이름(범주)일 수 있어 범위를 저장하지 않는다
  const xr = spec.kind === "bar" || spec.kind === "box" ? undefined : range(ev, "xaxis", spec.log_x);
  if (xr !== undefined) {
    next = { ...next, x_range: xr };
    changed = true;
  }
  const yr = range(ev, "yaxis", spec.log_y);
  if (yr !== undefined) {
    next = { ...next, y_range: yr };
    changed = true;
  }
  return changed ? next : null;
}

/** 범례 이름을 캔버스에서 고친 것(Plotly restyle {name}) → 보이는 시리즈 순서대로 이름. */
export function applyRestyle(spec: ChartSpec, update: Ev, indices: number[]): ChartSpec | null {
  const names = update.name;
  if (!Array.isArray(names) && typeof names !== "string") return null;
  const visible = spec.series.map((s, i) => (s.visible ? i : -1)).filter((i) => i >= 0);
  const series = [...spec.series];
  indices.forEach((trace, k) => {
    const at = visible[trace];
    const name = Array.isArray(names) ? names[k] : names;
    if (at !== undefined && typeof name === "string") series[at] = { ...series[at], label: name.slice(0, 120) };
  });
  return { ...spec, series };
}
