import type { Vec3 } from "@/lib/api/types";

export const VIEW_PRESETS = ["front", "side", "top", "perspective", "iso"] as const;
export type ViewPreset = (typeof VIEW_PRESETS)[number];

/** 위에서 내려다볼 때 궤도 조작이 막히지 않게 아주 조금 비튼다. */
const TOP_TILT = 1e-4;

/** 보기 방향(대상 → 카메라, 길이 1). up_axis 가 z 면 z 가 위. */
export function viewDirection(preset: ViewPreset, upAxis: "y" | "z"): Vec3 {
  const zUp = upAxis === "z";
  switch (preset) {
    case "front":
      return zUp ? [0, -1, 0] : [0, 0, 1];
    case "side":
      return [1, 0, 0];
    case "top":
      return normalize(zUp ? [0, -TOP_TILT, 1] : [0, 1, TOP_TILT]);
    case "perspective":
      return normalize(zUp ? [1.2, -1, 0.8] : [1.2, 0.8, 1]);
    case "iso":
      return normalize(zUp ? [1, -1, 1] : [1, 1, 1]);
  }
}

/** 화면 위쪽. */
export function upVector(upAxis: "y" | "z"): Vec3 {
  return upAxis === "z" ? [0, 0, 1] : [0, 1, 0];
}

/** 길이 1 로. */
export function normalize(v: Vec3): Vec3 {
  const length = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / length, v[1] / length, v[2] / length];
}

/** 반지름이 화면에 다 들어오는 거리(세로 시야각 fov, 여유 margin). */
export function fitDistance(radius: number, fovDegrees: number, margin = 1.25): number {
  const half = (fovDegrees * Math.PI) / 360;
  return (Math.max(radius, 1e-6) / Math.sin(half)) * margin;
}

/** 보는 거리에 맞는 카메라 near. 지금 값이 2배 안이면 그대로 둔다(움직이는 동안 매번 바뀌지 않게). */
export function depthNear(distance: number, now: number): number {
  const want = Math.max(distance / 1000, 1e-6);
  return now > want / 2 && now < want * 2 ? now : want;
}

/** 범위 [xmin,xmax,ymin,ymax,zmin,zmax] → 가운데와 반지름. */
export function sphereOfBounds(bounds: number[]): { center: Vec3; radius: number } {
  const center: Vec3 = [(bounds[0] + bounds[1]) / 2, (bounds[2] + bounds[3]) / 2, (bounds[4] + bounds[5]) / 2];
  const radius = Math.hypot(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4]) / 2;
  return { center, radius };
}

/** 그리드 한 칸 크기: 장면 크기에 맞춘 10의 거듭제곱. */
export function gridCell(radius: number | null): number {
  if (!radius || !Number.isFinite(radius) || radius <= 0) return 1;
  return 10 ** Math.floor(Math.log10(radius / 2));
}

/** 단면 평면: 축 방향 법선과 상수. flip 이 아니면 좌표 ≤ position 쪽을 남긴다. */
export function sectionPlane(axis: "x" | "y" | "z", position: number, flip: boolean): { normal: Vec3; constant: number } {
  const unit: Vec3 = axis === "x" ? [1, 0, 0] : axis === "y" ? [0, 1, 0] : [0, 0, 1];
  const sign = flip ? 1 : -1;
  return { normal: [unit[0] * sign, unit[1] * sign, unit[2] * sign], constant: flip ? -position : position };
}

/** 범위에서 한 축의 [최소, 최대]. */
export function axisRange(bounds: number[] | null, axis: "x" | "y" | "z"): [number, number] {
  if (!bounds) return [-1, 1];
  const i = axis === "x" ? 0 : axis === "y" ? 2 : 4;
  return bounds[i] === bounds[i + 1] ? [bounds[i] - 1, bounds[i] + 1] : [bounds[i], bounds[i + 1]];
}
