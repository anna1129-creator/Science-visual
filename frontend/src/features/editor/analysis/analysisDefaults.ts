import type { AnalysisKind, AnalysisParams, Dataset, Variable, Vec3 } from "@/lib/api/types";

const VTK = ["vtk", "vtu", "vtp", "vti"];
const ISO_COUNT = 1;
const SEED_COUNT = 50;
const SEED_RADIUS_RATIO = 0.1;

/** 스칼라처럼 쓸 수 있는 변수(크기 포함). 점 값 우선. */
function scalars(dataset: Dataset, pointOnly: boolean): Variable[] {
  const all = dataset.meta?.variables ?? [];
  const list = all.filter((v) => (pointOnly ? v.association === "point" : true));
  return [...list.filter((v) => v.association === "point"), ...list.filter((v) => v.association === "cell")];
}

/** 3성분 벡터. */
function vectors(dataset: Dataset, pointOnly: boolean): Variable[] {
  return scalars(dataset, pointOnly).filter((v) => v.components === 3);
}

/** 이 데이터셋에서 할 수 있는 계산. */
export function availableKinds(dataset: Dataset): AnalysisKind[] {
  if (!VTK.includes(dataset.format) || dataset.status !== "ready" || !dataset.meta) return [];
  const kinds: AnalysisKind[] = ["slice"];
  if (scalars(dataset, false).length) kinds.unshift("threshold");
  if (scalars(dataset, true).length) kinds.splice(kinds.indexOf("slice"), 0, "contour");
  if (vectors(dataset, true).length) kinds.push("streamlines");
  if (vectors(dataset, false).length) kinds.push("glyphs");
  if (dataset.meta.vtk_type === "ImageData" && scalars(dataset, false).length) kinds.push("volume");
  return kinds;
}

/** 원본 전체 범위(벡터는 크기). */
export function range(variable: Variable): [number, number] {
  const low = variable.components > 1 ? variable.magnitude?.min : variable.min[0];
  const high = variable.components > 1 ? variable.magnitude?.max : variable.max[0];
  return [low ?? 0, high ?? 1];
}

/** 범위 가운데. */
export function boundsCenter(bounds: number[] | null | undefined): Vec3 {
  if (!bounds) return [0, 0, 0];
  return [(bounds[0] + bounds[1]) / 2, (bounds[2] + bounds[3]) / 2, (bounds[4] + bounds[5]) / 2];
}

/** 대각선 길이. */
export function diagonal(bounds: number[] | null | undefined): number {
  if (!bounds) return 1;
  return Math.hypot(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4]) || 1;
}

/** 계산 기본 설정. 고칠 값은 사용자가 정한다. */
export function defaultParams(kind: AnalysisKind, dataset: Dataset): AnalysisParams {
  const bounds = dataset.meta?.bounds;
  const center = boundsCenter(bounds);
  switch (kind) {
    case "threshold": {
      const v = scalars(dataset, false)[0];
      const [low, high] = range(v);
      return { kind, variable: v.key, component: null, lower: low + (high - low) / 2, upper: high };
    }
    case "contour": {
      const v = scalars(dataset, true)[0];
      const [low, high] = range(v);
      const values = Array.from({ length: ISO_COUNT }, (_, i) => low + ((high - low) * (i + 1)) / (ISO_COUNT + 1));
      return { kind, variable: v.key, component: null, values };
    }
    case "slice":
      return { kind, origin: center, normal: [1, 0, 0] };
    case "streamlines":
      return {
        kind,
        vector: vectors(dataset, true)[0].key,
        seed: { kind: "sphere", center, radius: diagonal(bounds) * SEED_RADIUS_RATIO, count: SEED_COUNT },
        direction: "both",
        integrator: "rk4",
        max_length: null,
      };
    case "glyphs":
      return { kind, vector: vectors(dataset, false)[0].key, max_count: 2000 };
    case "volume":
      return { kind, variable: scalars(dataset, false)[0].key, component: null };
    case "surface":
      return { kind };
  }
}

/** 이 계산에 고를 수 있는 변수. */
export function variableChoices(kind: AnalysisKind, dataset: Dataset): Variable[] {
  if (kind === "contour") return scalars(dataset, true);
  if (kind === "streamlines") return vectors(dataset, true);
  if (kind === "glyphs") return vectors(dataset, false);
  return scalars(dataset, false);
}
