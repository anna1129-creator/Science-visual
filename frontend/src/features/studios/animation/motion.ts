import type { Animation } from "@/lib/api/types";

export const MAX_DURATION = 3600;
export const SPEEDS = [0.5, 0.75, 1.25, 1.5, 2] as const;

const at = (t: number, k: number) => Math.round(t * k * 1000) / 1000;

/**
 * 모션 속도: 모든 시각(카메라 · 물체 키 · 자막 · 장면 전환 · 길이)을 같은 비율로 늘이거나 줄인다.
 * factor 2 = 두 배 느리게(길이 두 배). 데이터 시각 맞추기가 켜져 있으면 1초당 단계 수를 반대로 바꿔 데이터와 어긋나지 않게 한다.
 * 모양 값은 바꾸지 않는다.
 */
export function rescaleAnimation(a: Animation, factor: number): Animation {
  if (!(factor > 0)) return a;
  return {
    ...a,
    duration: at(a.duration, factor),
    camera: a.camera.map((k) => ({ ...k, time: at(k.time, factor) })),
    tracks: a.tracks.map((tr) => ({
      ...tr,
      transform: tr.transform.map((k) => ({ ...k, time: at(k.time, factor) })),
      color_range: tr.color_range.map((k) => ({ ...k, time: at(k.time, factor) })),
      ...(tr.grow ? { grow: tr.grow.map((k) => ({ ...k, time: at(k.time, factor) })) } : {}),
    })),
    captions: a.captions?.map((c) => ({ ...c, start: at(c.start, factor), end: at(c.end, factor) })),
    cuts: a.cuts?.map((t) => at(t, factor)),
    data_time: a.data_time.enabled ? { ...a.data_time, steps_per_second: a.data_time.steps_per_second / factor } : a.data_time,
  };
}

/** 두 물체 중심 사이 거리(장면 단위). */
export function centerDistance(a: [number, number, number], b: [number, number, number]): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}
