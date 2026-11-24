import type { DataBinding, Dataset, DisplayVariable, Variable } from "@/lib/api/types";

/** 장면 물체가 고른 변수(메타 통계 · 표시 파일 번호). */
export function boundVariable(dataset: Dataset | undefined, binding: DataBinding | null): { meta: Variable; display: DisplayVariable } | null {
  if (!dataset?.meta || !dataset.display || !binding?.variable) return null;
  const meta = dataset.meta.variables.find((v) => v.key === binding.variable);
  const display = dataset.display.variables.find((v) => v.key === binding.variable);
  return meta && display ? { meta, display } : null;
}

/** 색으로 칠할 성분. 벡터에서 성분을 안 골랐으면 크기. */
export function effectiveComponent(variable: Variable, binding: DataBinding): number | "magnitude" | null {
  if (variable.components === 1) return null;
  if (binding.component === null) return "magnitude";
  if (typeof binding.component === "number" && binding.component >= variable.components) return "magnitude";
  return binding.component;
}

/** 원본 전체 데이터의 최소 · 최대(자동 범위). 값이 없으면 null. */
export function dataRange(variable: Variable, component: number | "magnitude" | null): [number, number] | null {
  let min: number | null | undefined;
  let max: number | null | undefined;
  if (component === "magnitude") {
    min = variable.magnitude?.min;
    max = variable.magnitude?.max;
  } else {
    const c = component ?? 0;
    min = variable.min[c];
    max = variable.max[c];
  }
  return min === null || min === undefined || max === null || max === undefined ? null : [min, max];
}

/** 실제로 쓸 색 범위. 직접 지정이면 그것, 아니면 자동. 같으면 폭을 0 으로 둔다(가운데 색). */
export function colorRange(variable: Variable, binding: DataBinding): [number, number] {
  if (binding.range.mode === "custom" && binding.range.min !== null && binding.range.max !== null) {
    return [binding.range.min, binding.range.max];
  }
  return dataRange(variable, effectiveComponent(variable, binding)) ?? [0, 1];
}
