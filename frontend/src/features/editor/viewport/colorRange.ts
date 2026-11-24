import type { DataBinding, Dataset, Derivation, Series, VariableStats } from "@/lib/api/types";

export interface ResolvedVariable {
  key: string;
  name: string;
  association: "point" | "cell";
  components: number;
  unit: string | null;
  displayIndex: number;
  stats: VariableStats;
  statsSource: "dataset" | "series" | "derived";
}

/** 색을 칠할 변수 찾기. 자동 범위는 원본 전체(시계열이면 모든 시각) 통계, 원본에 없으면 계산 결과 통계. */
export function resolveVariable(
  binding: DataBinding | null,
  dataset: Dataset | undefined,
  derivation?: Derivation | null,
  series?: Series | null,
): ResolvedVariable | null {
  const key = binding?.variable;
  if (!key) return null;
  const meta = dataset?.meta?.variables.find((v) => v.key === key);
  if (derivation) {
    const shown = derivation.display?.variables.find((v) => v.key === key);
    if (!shown) return null;
    const stats = meta && meta.components === shown.components ? meta : shown;
    return {
      key,
      name: shown.name,
      association: shown.association,
      components: shown.components,
      unit: meta?.unit ?? null,
      displayIndex: shown.index,
      stats,
      statsSource: stats === shown ? "derived" : "dataset",
    };
  }
  const shown = dataset?.display?.variables.find((v) => v.key === key);
  if (!meta || !shown) return null;
  const seriesStats = series?.stats[key];
  return {
    key,
    name: meta.name,
    association: shown.association,
    components: meta.components,
    unit: meta.unit,
    displayIndex: shown.index,
    stats: seriesStats ?? meta,
    statsSource: seriesStats ? "series" : "dataset",
  };
}

/** 색으로 칠할 성분. 벡터에서 성분을 안 골랐으면 크기. */
export function effectiveComponent(components: number, binding: DataBinding): number | "magnitude" | null {
  if (components === 1) return null;
  if (binding.component === null) return "magnitude";
  if (typeof binding.component === "number" && binding.component >= components) return "magnitude";
  return binding.component;
}

/** 통계의 최소 · 최대. 값이 없으면 null. */
export function dataRange(stats: VariableStats, component: number | "magnitude" | null): [number, number] | null {
  let min: number | null | undefined;
  let max: number | null | undefined;
  if (component === "magnitude") {
    min = stats.magnitude?.min;
    max = stats.magnitude?.max;
  } else {
    const c = component ?? 0;
    min = stats.min[c];
    max = stats.max[c];
  }
  return min === null || min === undefined || max === null || max === undefined ? null : [min, max];
}

/** 실제로 쓸 색 범위. 직접 지정이면 그것, 아니면 자동. */
export function colorRange(variable: ResolvedVariable, binding: DataBinding): [number, number] {
  if (binding.range.mode === "custom" && binding.range.min !== null && binding.range.max !== null) {
    return [binding.range.min, binding.range.max];
  }
  return dataRange(variable.stats, effectiveComponent(variable.components, binding)) ?? [0, 1];
}
