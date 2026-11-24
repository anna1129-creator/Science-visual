import type { DataBinding, Dataset, Series } from "@/lib/api/types";

export interface TimeSteps {
  name: string;
  values: (number | null)[];
  labels: string[];
}

/** 이 물체가 고를 수 있는 시각. 시계열이 먼저, 없으면 CSV 시간 열. 둘 다 없으면 null. */
export function timeSteps(binding: DataBinding, dataset: Dataset | undefined, series: Series | null): TimeSteps | null {
  if (binding.series_id !== null && series) {
    return { name: "t", values: series.times, labels: series.times.map((v, i) => (v === null ? `#${i + 1}` : String(v))) };
  }
  const steps = dataset?.display?.time_steps;
  if (!steps) return null;
  return { name: steps.column, values: steps.values, labels: steps.values.map(String) };
}

/** 다음 단계(끝에서 처음으로). */
export function nextStep(index: number, count: number, delta = 1): number {
  if (count <= 0) return 0;
  return (((index + delta) % count) + count) % count;
}
