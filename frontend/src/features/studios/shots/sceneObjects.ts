import type { Animation, ObjectKey, ObjectTrack, Scene, SceneObject, Vec3 } from "@/lib/api/types";
import { objectAt } from "@/features/editor/animation/evaluate";
import { newId } from "@/features/editor/state/defaults";

/**
 * 영상 속 장면 하나에서 물체 하나만 고치기. 움직임 키를 장면의 앞뒤에서 나눠 그 사이만 바꾸므로 다른 장면은 그대로다.
 * 색 · 모양처럼 키가 없는 것은 그 장면에만 나오는 복사본을 만들어 고친다(원래 물체는 그 장면에서만 숨긴다).
 */
export interface VideoScene {
  index: number;
  title: string;
  subtitle: string;
  start: number;
  end: number;
}

const GAP = 0.02; // 장면 경계에서 값이 바로 바뀌게 두는 간격(초)
const EPS = 1e-4;
const SPLIT = 40; // 경계에 걸친 움직임은 잘게 나눠 원래 빠르기를 지킨다
const round = (t: number) => Math.round(t * 1e6) / 1e6;

/** 영상의 장면들: 장면 목록이 있으면 그것, 없으면 자막마다 하나, 둘 다 없으면 영상 전체. */
export function videoScenes(anim: Animation): VideoScene[] {
  if (anim.shots?.length) {
    let t = 0;
    return anim.shots.map((s, i) => {
      const start = t;
      t += s.duration;
      return { index: i, title: s.title, subtitle: s.subtitle, start: round(start), end: round(t) };
    });
  }
  const list = (anim.captions ?? []).map((c, index) => ({ ...c, index })).sort((a, b) => a.start - b.start);
  if (!list.length) return [{ index: -1, title: "", subtitle: "", start: 0, end: anim.duration }];
  return list.map((c, i) => ({ index: c.index, title: c.title, subtitle: c.subtitle, start: i ? c.start : 0, end: list[i + 1]?.start ?? anim.duration })).filter((s) => s.end - s.start > GAP * 3);
}

const trackOf = (anim: Animation, id: string) => anim.tracks.find((tr) => tr.object_id === id);

/** 장면 가운데에서의 물체 상태(돌기는 빼고). */
export function stateIn(scene: Scene, obj: SceneObject, range: VideoScene) {
  return keyAt(scene, obj, (range.start + range.end) / 2);
}
function keyAt(scene: Scene, obj: SceneObject, time: number): ObjectKey {
  const track = trackOf(scene.animation, obj.id);
  const s = objectAt(track ? { ...track, spin: null } : undefined, obj, time, scene.animation.interpolation);
  return { time: round(time), position: s.position, rotation: s.rotation, scale: s.scale, opacity: s.opacity, visible: s.visible };
}

/** 이 장면에서 보이는지. 앞뒤 장면과 겹쳐 사라지고 나타나는 짧은 동안(0.5초까지)은 치지 않는다. */
export function shownIn(scene: Scene, obj: SceneObject, range: VideoScene): boolean {
  const long = range.end - range.start, edge = Math.min(0.5, long * 0.15);
  return [0, 0.25, 0.5, 0.75, 1].some((f) => {
    const s = keyAt(scene, obj, range.start + edge + (long - 2 * edge) * f);
    return s.visible && s.opacity > 0.01;
  });
}

/** 보임은 앞 키의 값이 그대로 이어지므로 움직임이 있는지 볼 때는 뺀다. */
const same = (a: ObjectKey, b: ObjectKey) => JSON.stringify({ ...a, time: 0, visible: true }) === JSON.stringify({ ...b, time: 0, visible: true });

/** range 안의 키는 inside 로, 밖의 키는 outside 로 바꾼다. 경계에서는 값이 바로 바뀐다. */
function split(scene: Scene, obj: SceneObject, range: VideoScene, inside: (k: ObjectKey) => ObjectKey, outside: (k: ObjectKey) => ObjectKey = (k) => k): ObjectKey[] {
  const keys = [...(trackOf(scene.animation, obj.id)?.transform ?? [])].sort((a, b) => a.time - b.time);
  const times = new Set(keys.map((k) => k.time));
  const { start, end } = range;
  const last = scene.animation.duration;
  const marks = [...(start > EPS ? [start - GAP] : []), start, end - GAP, ...(end < last - EPS ? [end] : [])].map(round);
  for (let i = 0; i < keys.length - 1; i++) {
    const a = keys[i], b = keys[i + 1];
    const cut = marks.some((m) => m > a.time + EPS && m < b.time - EPS);
    if (cut && !same(a, b)) for (let k = 1; k < SPLIT; k++) times.add(round(a.time + ((b.time - a.time) * k) / SPLIT));
  }
  marks.forEach((m) => times.add(m));
  const ordered = [...times].sort((a, b) => a - b).filter((t, i, all) => marks.includes(t) || !marks.some((m) => Math.abs(m - t) < GAP / 2 && m !== t) || all.length === 1);
  return ordered.filter((t) => !(t > start - GAP + EPS && t < start - EPS) && !(t > end - GAP + EPS && t < end - EPS)).map((t) => {
    const exact = keys.find((k) => k.time === t) ?? keyAt(scene, obj, t);
    return t >= start - EPS && t < end - EPS ? inside({ ...exact, time: t }) : outside({ ...exact, time: t });
  });
}

function withKeys(scene: Scene, id: string, transform: ObjectKey[]): Scene {
  const old = trackOf(scene.animation, id);
  const track: ObjectTrack = { ...(old ?? { object_id: id, color_range: [] }), transform };
  return { ...scene, animation: { ...scene.animation, tracks: old ? scene.animation.tracks.map((tr) => (tr === old ? track : tr)) : [...scene.animation.tracks, track] } };
}

export interface ObjectChange {
  visible?: boolean;
  /** 장면 가운데에서의 값. 장면 안에서 변하는 값이면 같은 비율 · 같은 만큼 바꾼다. */
  opacity?: number;
  scale?: number;
  position?: Vec3;
}

/** 이 장면에서만 물체 하나의 보임 · 불투명도 · 크기 · 위치를 바꾼다. 이 장면에만 나오는 물체(alone)면 사라지는 동안까지 통째로. */
export function changeIn(scene: Scene, id: string, range: VideoScene, to: ObjectChange, alone = false): Scene {
  const obj = scene.objects.find((o) => o.id === id);
  if (!obj) return scene;
  const now = stateIn(scene, obj, range);
  const size = Math.max(...now.scale.map(Math.abs)) || 1;
  const faded = now.opacity <= 0.01;
  const next = (k: ObjectKey): ObjectKey => ({
    ...k,
    visible: to.visible ?? k.visible,
    // 켰는데 투명해서 안 보이면 진하게
    opacity: to.opacity !== undefined ? (faded ? to.opacity : Math.max(0, Math.min(1, (k.opacity * to.opacity) / now.opacity))) : to.visible && faded ? 1 : k.opacity,
    scale: to.scale !== undefined && to.scale > 0 ? (k.scale.map((v) => (v * to.scale!) / size) as Vec3) : k.scale,
    position: to.position ? (k.position.map((v, i) => v + to.position![i] - now.position[i]) as Vec3) : k.position,
  });
  const keys = trackOf(scene.animation, id)?.transform ?? [];
  if (alone && to.visible === undefined) return withKeys(scene, id, (keys.length ? keys : [keyAt(scene, obj, 0)]).map(next));
  return withKeys(scene, id, split(scene, obj, range, next));
}

/** 이 장면에만 나오는 물체인지(색 · 모양을 바꿔도 다른 장면이 달라지지 않는다). */
export function onlyHere(scene: Scene, obj: SceneObject, range: VideoScene, all: VideoScene[]): boolean {
  return shownIn(scene, obj, range) && !all.some((s) => s.start !== range.start && shownIn(scene, obj, s));
}

/** 이 장면에서만 쓸 복사본을 만들고 원래 물체는 이 장면에서 숨긴다. */
export function forkIn(scene: Scene, id: string, range: VideoScene, name: string): { scene: Scene; id: string } {
  const at = scene.objects.findIndex((o) => o.id === id);
  const obj = scene.objects[at];
  if (!obj) return { scene, id };
  const copy: SceneObject = { ...structuredClone(obj), id: newId(), name: name.slice(0, 120) };
  const old = trackOf(scene.animation, id);
  const anim = { ...scene.animation, tracks: [...scene.animation.tracks, { ...(old ? structuredClone(old) : { color_range: [], transform: [] }), object_id: copy.id }],
    particles: [...scene.animation.particles, ...scene.animation.particles.filter((p) => p.object_id === id).map((p) => ({ ...structuredClone(p), object_id: copy.id }))] };
  const both: Scene = { ...scene, objects: [...scene.objects.slice(0, at + 1), copy, ...scene.objects.slice(at + 1)], animation: anim };
  const mine = withKeys(both, copy.id, split(both, copy, range, (k) => k, (k) => ({ ...k, visible: false })));
  return { scene: withKeys(mine, id, split(mine, obj, range, (k) => ({ ...k, visible: false }))), id: copy.id };
}

/** 장면의 제목 · 둘째 줄(화면 자막)만 바꾼다. */
export function retitle(anim: Animation, s: VideoScene, patch: { title?: string; subtitle?: string }): Animation {
  if (s.index < 0) return anim;
  if (!anim.shots?.length) return { ...anim, captions: (anim.captions ?? []).map((c, i) => (i === s.index ? { ...c, ...patch, title: (patch.title ?? c.title) || " " } : c)) };
  return { ...anim, shots: anim.shots.map((x, i) => (i === s.index ? { ...x, ...patch } : x)),
    captions: (anim.captions ?? []).map((c) => (Math.abs(c.start - s.start) < EPS ? { ...c, ...patch, title: (patch.title ?? c.title) || " " } : c)) };
}
