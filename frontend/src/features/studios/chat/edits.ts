import type { Animation, CameraKey, Scene, Spin, Vec3 } from "@/lib/api/types";
import { applyShots, type ShotPlan } from "@/features/studios/shots/shotCamera";

/**
 * 말로 편집이 실제로 바꾸는 일. 모두 순수 함수(장면 → 새 장면)라 한 번의 편집으로 묶이고 실행 취소가 된다.
 * 장면(구간) = 장면 목록(shots)이 있으면 그것, 없으면(줄거리로 만든 장면) 장면 전환(cuts) 사이.
 */
export interface Segment {
  index: number;
  start: number;
  end: number;
  title: string;
}

type Whole = { center: Vec3; radius: number };
const round = (v: number) => Math.round(v * 1e6) / 1e6;
export const ZOOM_MIN = 0.25;
export const ZOOM_MAX = 4;
export const SECONDS_MIN = 0.5;
export const SECONDS_MAX = 120;
export const SPIN_MAX = 720;

export function segmentsOf(anim: Animation): Segment[] {
  const shots = (anim.shots ?? []) as ShotPlan[];
  if (shots.length) {
    let t = 0;
    return shots.map((s, index) => {
      const seg = { index, start: round(t), end: round(t + s.duration), title: s.title };
      t += s.duration;
      return seg;
    });
  }
  const cuts = [...(anim.cuts ?? [])].filter((c) => c > 0 && c < anim.duration).sort((a, b) => a - b);
  const bounds = [0, ...cuts, anim.duration];
  return bounds.slice(0, -1).map((start, index) => {
    const end = bounds[index + 1];
    const here = (anim.captions ?? []).filter((c) => Math.abs(c.start - start) < 0.01);
    return { index, start, end, title: here.length ? here[here.length - 1].title : "" };
  });
}

/** 시각 t 가 든 장면 번호. */
export function segmentAt(segments: Segment[], t: number): number {
  const found = segments.findIndex((s) => t >= s.start && t < s.end);
  return found >= 0 ? found : Math.max(0, segments.length - 1);
}

/** 물체 색. measured_metal 이 있으면 렌더는 측정 굴절률로 그리므로, dropMeasured 면 그것을 끄고 이 색으로 그린다. */
export function recolor(scene: Scene, objectId: string, hex: string, dropMeasured: boolean): Scene {
  return {
    ...scene,
    objects: scene.objects.map((o) => {
      if (o.id !== objectId) return o;
      const material = { ...o.material, base_color: hex };
      if (dropMeasured) material.measured_metal = null;
      return { ...o, material };
    }),
  };
}

export function spinOf(anim: Animation, objectId: string): Spin | null {
  return anim.tracks.find((tr) => tr.object_id === objectId)?.spin ?? null;
}

/** 물체의 일정 속도 회전을 넣거나(spin) 없앤다(null). 키 · 불투명도 · 자라나기는 그대로. */
export function setSpin(anim: Animation, objectId: string, spin: Spin | null): Animation {
  const old = anim.tracks.find((tr) => tr.object_id === objectId);
  const clean = spin ? { ...spin, deg_per_s: Math.max(-SPIN_MAX, Math.min(SPIN_MAX, round(spin.deg_per_s))) } : null;
  const track = old ? { ...old, spin: clean } : { object_id: objectId, transform: [], color_range: [], spin: clean };
  return { ...anim, tracks: old ? anim.tracks.map((tr) => (tr.object_id === objectId ? track : tr)) : [...anim.tracks, track] };
}

/**
 * 장면 하나의 줌. factor = 지금보다 몇 배 가까이(2 = 두 배 가까이, 0.5 = 두 배 멀리).
 * 장면 목록이 있으면 그 장면의 zoom 값을 바꿔 카메라 키를 다시 만들고, 없으면 그 구간 카메라 키를 바라보는 점 쪽으로 당긴다.
 */
export function zoomSegment(anim: Animation, scene: Pick<Scene, "objects" | "view" | "camera">, index: number, factor: number, whole: Whole): Animation {
  const shots = (anim.shots ?? []) as ShotPlan[];
  if (shots.length) {
    const next = shots.map((s, i) => (i === index ? { ...s, zoom: clamp(round((s.zoom ?? 1) * factor), ZOOM_MIN, ZOOM_MAX) } : s));
    return { ...applyShots(anim, next, scene, whole), tracks: anim.tracks };
  }
  const seg = segmentsOf(anim)[index];
  if (!seg) return anim;
  const last = index === segmentsOf(anim).length - 1;
  const inside = (k: CameraKey) => k.time >= seg.start - 1e-9 && (last ? k.time <= seg.end + 1e-9 : k.time < seg.end - 1e-9);
  const camera = anim.camera.map((k) =>
    inside(k) ? { ...k, position: [0, 1, 2].map((i) => round(k.target[i] + (k.position[i] - k.target[i]) / factor)) as Vec3 } : k,
  );
  return { ...anim, camera };
}

/** 장면 하나의 길이를 seconds 로. 그 구간 안의 시각은 늘리거나 줄이고, 뒤의 시각은 차이만큼 민다(키 · 자막 · 전환 · 회전 모두). */
export function retimeSegment(anim: Animation, scene: Pick<Scene, "objects" | "view" | "camera">, index: number, seconds: number, whole: Whole): Animation {
  const seg = segmentsOf(anim)[index];
  if (!seg) return anim;
  const length = clamp(round(seconds), SECONDS_MIN, SECONDS_MAX);
  const old = seg.end - seg.start;
  const map = (t: number) => round(t <= seg.start ? t : t >= seg.end ? t + length - old : seg.start + ((t - seg.start) * length) / old);
  const tracks = anim.tracks.map((tr) => ({
    ...tr,
    transform: tr.transform.map((k) => ({ ...k, time: map(k.time) })),
    color_range: tr.color_range.map((k) => ({ ...k, time: map(k.time) })),
    ...(tr.grow ? { grow: tr.grow.map((k) => ({ ...k, time: map(k.time) })) } : {}),
    ...(tr.spin ? { spin: { ...tr.spin, start: map(tr.spin.start), end: tr.spin.end === null ? null : map(tr.spin.end) } } : {}),
  }));
  const shots = (anim.shots ?? []) as ShotPlan[];
  if (shots.length) {
    const next = shots.map((s, i) => (i === index ? { ...s, duration: length } : s));
    return { ...applyShots(anim, next, scene, whole), tracks };
  }
  return {
    ...anim,
    tracks,
    camera: anim.camera.map((k) => ({ ...k, time: map(k.time) })),
    captions: (anim.captions ?? []).map((c) => ({ ...c, start: map(c.start), end: map(c.end) })),
    cuts: (anim.cuts ?? []).map(map),
    duration: map(anim.duration),
  };
}

/** 물체가 처음 보이는 시각(보여 주려고 그 시각으로 옮길 때). 키가 없으면 0. */
export function firstVisible(anim: Animation, objectId: string): number {
  const keys = anim.tracks.find((tr) => tr.object_id === objectId)?.transform ?? [];
  const shown = [...keys].sort((a, b) => a.time - b.time).find((k) => k.visible && k.opacity > 0.05);
  return shown ? shown.time : 0;
}

function clamp(v: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, v));
}
