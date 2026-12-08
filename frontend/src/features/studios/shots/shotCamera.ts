import type { Animation, CameraKey, Caption, Scene, SceneObject, Vec3 } from "@/lib/api/types";
import { chiralWidth } from "@/features/editor/chirality/structures/catalog";

/** 장면 목록의 카메라 움직임(서버 scene.py CameraMove 와 같은 이름). 극적인 느낌은 카메라로만, 모양 값은 바꾸지 않는다. */
export type CameraMove = "manual" | "static" | "scale_zoom_in" | "pull_back_reveal" | "orbit_left" | "orbit_right" | "crane_over" | "push_hold_pull" | "tracking_turn" | "arc_tilt";
export const CAMERA_MOVES: CameraMove[] = ["manual", "scale_zoom_in", "pull_back_reveal", "orbit_left", "orbit_right", "crane_over", "push_hold_pull", "tracking_turn", "arc_tilt", "static"];

export interface ShotPlan {
  id: string;
  title: string;
  subtitle: string;
  duration: number;
  move: CameraMove;
  target: string | null;
  caption: boolean;
  /** 카메라 거리 ÷ zoom(2 = 두 배 가까이). 없으면 1. */
  zoom?: number;
  /** move = manual: 화면을 직접 움직여 저장한 시작 · 끝 화면. */
  start_view?: View | null;
  end_view?: View | null;
}
export interface View { position: Vec3; target: Vec3; fov: number }

/** 움직임 하나 = 시간 비율 f(0~1)마다 방향(방위각 · 고도, 도) · 거리(반지름의 배수) · 옆으로 비켜 감(반지름의 배수). */
type Point = { f: number; az: number; el: number; d: number; shift?: number };
const PATHS: Record<Exclude<CameraMove, "manual">, Point[]> = {
  static: [{ f: 0, az: 0, el: 20, d: 3.5 }, { f: 1, az: 0, el: 20, d: 3.5 }],
  // 크기를 넘나드는 줌인: 아주 멀리(작은 점)에서 확 다가가 표면 접사까지
  scale_zoom_in: [{ f: 0, az: 0, el: 15, d: 60 }, { f: 0.55, az: 6, el: 18, d: 6 }, { f: 1, az: 12, el: 20, d: 1.8 }],
  pull_back_reveal: [{ f: 0, az: 0, el: 15, d: 1.6 }, { f: 0.5, az: -8, el: 18, d: 4 }, { f: 1, az: -16, el: 22, d: 9 }],
  orbit_left: [{ f: 0, az: 0, el: 18, d: 4.5 }, { f: 0.33, az: -60, el: 20, d: 4.1 }, { f: 0.66, az: -120, el: 22, d: 3.6 }, { f: 0.86, az: -180, el: 20, d: 3.3 }, { f: 1, az: -165, el: 18, d: 3.3 }],
  orbit_right: [{ f: 0, az: 0, el: 18, d: 4.5 }, { f: 0.33, az: 60, el: 20, d: 4.1 }, { f: 0.66, az: 120, el: 22, d: 3.6 }, { f: 0.86, az: 180, el: 20, d: 3.3 }, { f: 1, az: 165, el: 18, d: 3.3 }],
  crane_over: [{ f: 0, az: 0, el: -8, d: 4 }, { f: 0.5, az: 30, el: 35, d: 3.6 }, { f: 1, az: 70, el: 72, d: 3.2 }],
  push_hold_pull: [{ f: 0, az: 0, el: 15, d: 6 }, { f: 0.35, az: 5, el: 17, d: 2.2 }, { f: 0.65, az: 8, el: 17, d: 2.2 }, { f: 1, az: 12, el: 20, d: 5 }],
  tracking_turn: [{ f: 0, az: -50, el: 12, d: 5, shift: -3 }, { f: 0.6, az: 15, el: 15, d: 4.5, shift: 1.5 }, { f: 1, az: 40, el: 18, d: 4, shift: 0 }],
  arc_tilt: [{ f: 0, az: -20, el: 10, d: 4 }, { f: 1, az: 40, el: 28, d: 3.6 }],
};
const GAP = 0.02; // 장면 경계: 앞 장면의 마지막 키를 조금 앞당겨 같은 시각에 키가 두 개 생기지 않게(바로 넘어감 = 장면 전환)
const rad = (deg: number) => (deg * Math.PI) / 180;
const round = (v: number) => Math.round(v * 1e6) / 1e6;

/** 방향 벡터(위쪽 축에 맞춤). */
function direction(az: number, el: number, up: "y" | "z"): Vec3 {
  const a = rad(az);
  const e = rad(el);
  return up === "y" ? [Math.cos(e) * Math.sin(a), Math.sin(e), Math.cos(e) * Math.cos(a)] : [Math.cos(e) * Math.sin(a), -Math.cos(e) * Math.cos(a), Math.sin(e)];
}

/** 물체를 감싸는 구(중심 · 반지름). 카이럴 모형은 실제 크기(nm), 나머지는 장면 전체 구를 쓴다. */
export function objectSphere(obj: SceneObject | null, scene: { center: Vec3; radius: number }): { center: Vec3; radius: number } {
  if (!obj) return scene;
  const s = Math.max(...obj.transform.scale.map((v) => Math.abs(v))) || 1;
  const chiral = obj.shape?.kind === "chiral" && obj.shape.chiral ? chiralWidth(obj.shape.chiral) : 0;
  const radius = chiral > 0 ? (chiral / 2) * s * 1.15 : scene.radius || 1;
  return { center: obj.transform.position, radius };
}

/** 장면 하나의 카메라 키. last 가 아니면 마지막 키를 GAP 만큼 앞당긴다. */
/** 직접 정한 장면: 저장한 시작 화면 → 끝 화면(없으면 시작 화면에 머묾). */
export function manualKeys(start: View, end: View | null | undefined, t0: number, duration: number, last: boolean): CameraKey[] {
  const t1 = last ? t0 + duration : Math.max(t0 + duration * 0.9, t0 + duration - GAP);
  const b = end ?? start;
  return [
    { time: round(t0), position: start.position, target: start.target, fov: start.fov },
    { time: round(t1), position: b.position, target: b.target, fov: b.fov },
  ];
}

export function shotKeys(move: Exclude<CameraMove, "manual">, t0: number, duration: number, sphere: { center: Vec3; radius: number }, up: "y" | "z", baseAz: number, fov: number, last: boolean, zoom = 1): CameraKey[] {
  const { center, radius } = sphere;
  const r = (radius > 0 ? radius : 1) / (zoom > 0 ? zoom : 1);
  return PATHS[move].map((p, i, all) => {
    let time = t0 + p.f * duration;
    if (i === all.length - 1 && !last) time = Math.max(t0 + duration * 0.9, t0 + duration - GAP);
    const dir = direction(baseAz + p.az, p.el, up);
    const right = direction(baseAz + p.az + 90, 0, up);
    const shift = (p.shift ?? 0) * r;
    const position: Vec3 = [0, 1, 2].map((k) => round(center[k] + dir[k] * p.d * r + right[k] * shift)) as Vec3;
    const target: Vec3 = [0, 1, 2].map((k) => round(center[k] + right[k] * shift * 0.3)) as Vec3;
    return { time: round(time), position, target, fov };
  });
}

/** 장면 목록 → 카메라 키 · 자막 · 장면 전환 · 길이(모양 값 · 물체 키는 그대로). */
export function applyShots(anim: Animation, shots: ShotPlan[], scene: Pick<Scene, "objects" | "view" | "camera">, whole: { center: Vec3; radius: number }): Animation {
  if (!shots.length) return { ...anim, shots };
  const up = scene.view.up_axis;
  const fov = scene.camera?.fov ?? 40;
  const camera: CameraKey[] = [];
  const captions: Caption[] = [];
  const cuts: number[] = [];
  let t = 0;
  shots.forEach((shot, i) => {
    const obj = shot.target ? (scene.objects.find((o) => o.id === shot.target) ?? null) : null;
    const sphere = objectSphere(obj, whole);
    const last = i === shots.length - 1;
    if (shot.move === "manual" && shot.start_view) camera.push(...manualKeys(shot.start_view, shot.end_view, t, shot.duration, last));
    else camera.push(...shotKeys(shot.move === "manual" ? "static" : shot.move, t, shot.duration, sphere, up, 35 + i * 25, fov, last, shot.zoom ?? 1));
    if (shot.caption && shot.title.trim()) captions.push({ start: round(t), end: round(t + shot.duration), title: shot.title.trim(), subtitle: shot.subtitle, place: "lower_left", visible: true });
    if (i > 0) cuts.push(round(t));
    t += shot.duration;
  });
  return { ...anim, shots, camera, captions, cuts, duration: round(t) };
}

/** 줄거리로 만든 장면: 자막(장면마다 하나)을 장면 목록으로 바꾼다 — 길이는 자막 구간, 대상은 첫 구조 물체. */
export function shotsFromCaptions(anim: Animation, objects: SceneObject[]): ShotPlan[] {
  const target = objects.find((o) => o.shape?.kind === "chiral")?.id ?? null;
  const moves: CameraMove[] = ["scale_zoom_in", "orbit_left", "push_hold_pull", "crane_over", "pull_back_reveal", "tracking_turn", "orbit_right", "arc_tilt"];
  return (anim.captions ?? []).map((c, i) => ({
    id: `shot_${i + 1}_${Math.random().toString(36).slice(2, 7)}`, title: c.title, subtitle: c.subtitle, duration: round(Math.max(0.5, c.end - c.start)),
    move: moves[i % moves.length], target, caption: c.visible !== false,
  }));
}

export function newShot(target: string | null, title: string, index: number): ShotPlan {
  const moves: CameraMove[] = ["scale_zoom_in", "orbit_left", "push_hold_pull", "crane_over", "pull_back_reveal", "orbit_right"];
  return { id: `shot_${Date.now().toString(36)}_${index}`, title, subtitle: "", duration: 5, move: moves[index % moves.length], target, caption: true };
}
