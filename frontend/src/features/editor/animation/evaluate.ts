import type { Animation, CameraKey, CameraState, Caption, DataTime, Interpolation, ObjectTrack, Scene, SceneObject, Spin, Vec3 } from "@/lib/api/types";

/**
 * 타임라인 계산. 서버 backend/app/render/timeline.py 와 같은 규칙이고, 두 쪽 테스트가 같은 값을 확인한다.
 * - 카메라 · 물체 · 색 범위는 키 사이를 보간한다(보기 설정이므로).
 * - 보임(visible)은 앞 키 값을 유지한다.
 * - 데이터 단계는 보간하지 않는다. 그 시각까지 지난 실제 단계를 보여 준다.
 */

const EPS = 1e-9;

/** 프레임마다 시각. 0 부터 1/fps 간격. */
export function frameTimes(duration: number, fps: number): number[] {
  const count = Math.max(1, Math.round(duration * fps));
  return Array.from({ length: count }, (_, i) => i / fps);
}

export function frameCount(animation: Animation): number {
  return Math.max(1, Math.round(animation.duration * animation.fps));
}

/** 시각을 프레임에 맞추기(키 시각이 소수 오차로 어긋나지 않게). */
export function snapTime(t: number, fps: number): number {
  return Math.round(t * fps) / fps;
}

export function ease(u: number, mode: Interpolation): number {
  const v = Math.min(1, Math.max(0, u));
  return mode === "smooth" || mode === "spline" ? v * v * (3 - 2 * v) : v;
}

/** t 를 감싸는 두 키와 비율. 처음 앞 · 끝 뒤는 끝 키 그대로. */
export function bracket<T extends { time: number }>(keys: T[], t: number): [T, T, number] | null {
  if (keys.length === 0) return null;
  const ordered = [...keys].sort((a, b) => a.time - b.time);
  const first = ordered[0];
  const last = ordered[ordered.length - 1];
  if (t <= first.time) return [first, first, 0];
  if (t >= last.time) return [last, last, 0];
  for (let i = 0; i < ordered.length - 1; i += 1) {
    const a = ordered[i];
    const b = ordered[i + 1];
    if (a.time <= t && t < b.time) return [a, b, (t - a.time) / (b.time - a.time)];
  }
  return [last, last, 0];
}

const lerp = (a: number, b: number, u: number) => a + (b - a) * u;
const lerp3 = (a: Vec3, b: Vec3, u: number): Vec3 => [lerp(a[0], b[0], u), lerp(a[1], b[1], u), lerp(a[2], b[2], u)];

/** 3차 에르미트(서버 timeline.hermite 와 같다). */
export function hermite(p0: number, p1: number, m0: number, m1: number, h: number, u: number): number {
  const u2 = u * u;
  const u3 = u2 * u;
  return (2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + u) * h * m0 + (-2 * u3 + 3 * u2) * p1 + (u3 - u2) * h * m1;
}

/** 시간 간격이 고르지 않은 캣멀-롬 곡선(서버 timeline.spline_at 과 같다). 처음 · 끝 키는 기울기 0. */
export function splineAt(keys: CameraKey[], t: number, pick: (k: CameraKey) => number[]): number[] {
  const ordered = [...keys].sort((a, b) => a.time - b.time);
  if (t <= ordered[0].time) return pick(ordered[0]);
  if (t >= ordered[ordered.length - 1].time) return pick(ordered[ordered.length - 1]);
  let i = 0;
  while (!(ordered[i].time <= t && t < ordered[i + 1].time)) i++;
  const slope = (j: number) => {
    if (j === 0 || j === ordered.length - 1) return null;
    const a = pick(ordered[j - 1]);
    const b = pick(ordered[j + 1]);
    const dt = ordered[j + 1].time - ordered[j - 1].time;
    return a.map((x, k) => (b[k] - x) / dt);
  };
  const a = ordered[i];
  const b = ordered[i + 1];
  const h = b.time - a.time;
  const u = (t - a.time) / h;
  const pa = pick(a);
  const pb = pick(b);
  const ma = slope(i) ?? pa.map(() => 0);
  const mb = slope(i + 1) ?? pa.map(() => 0);
  return pa.map((x, k) => hermite(x, pb[k], ma[k], mb[k], h, u));
}

export function cameraAt(animation: Animation, t: number, fallback: CameraState | null): CameraState | null {
  const found = bracket<CameraKey>(animation.camera, t);
  if (!found) return fallback;
  if (animation.interpolation === "spline" && animation.camera.length > 2) {
    const keys = animation.camera;
    return {
      position: splineAt(keys, t, (k) => k.position) as Vec3,
      target: splineAt(keys, t, (k) => k.target) as Vec3,
      fov: splineAt(keys, t, (k) => [k.fov])[0],
    };
  }
  const [a, b, raw] = found;
  const u = ease(raw, animation.interpolation);
  return { position: lerp3(a.position, b.position, u), target: lerp3(a.target, b.target, u), fov: lerp(a.fov, b.fov, u) };
}

export interface ObjectState {
  position: Vec3;
  rotation: Vec3;
  scale: Vec3;
  opacity: number;
  visible: boolean;
}

export function objectAt(track: ObjectTrack | undefined, obj: SceneObject, t: number, mode: Interpolation): ObjectState {
  const base: ObjectState = { ...obj.transform, opacity: obj.opacity, visible: obj.visible };
  const found = track ? bracket(track.transform, t) : null;
  let state = base;
  if (found) {
    const [a, b, raw] = found;
    const u = ease(raw, mode);
    state = {
      position: lerp3(a.position, b.position, u),
      rotation: lerp3(a.rotation, b.rotation, u),
      scale: lerp3(a.scale, b.scale, u),
      opacity: lerp(a.opacity, b.opacity, u),
      visible: a.visible,
    };
  }
  if (track?.spin) {
    const rotation = [...state.rotation] as Vec3;
    rotation[track.spin.axis] += spinAngle(track.spin, t);
    state = { ...state, rotation };
  }
  return state;
}

/** 일정한 속도 회전으로 더해지는 각도(도). 서버 timeline.spin_angle 과 같다. */
export function spinAngle(spin: Spin, t: number): number {
  const until = spin.end === null || spin.end === undefined ? t : Math.min(t, spin.end);
  return spin.deg_per_s * Math.max(0, until - spin.start);
}

/** 자라나기 반지름(키가 없으면 null = 다 보임). 서버 timeline.grow_at 과 같다. */
export function growAt(track: ObjectTrack | undefined, t: number, mode: Interpolation): number | null {
  const found = track?.grow ? bracket(track.grow, t) : null;
  if (!found) return null;
  const [a, b, raw] = found;
  return lerp(a.radius, b.radius, ease(raw, mode));
}

export function rangeAt(track: ObjectTrack | undefined, t: number, mode: Interpolation): [number, number] | null {
  const found = track ? bracket(track.color_range, t) : null;
  if (!found) return null;
  const [a, b, raw] = found;
  const u = ease(raw, mode);
  return [lerp(a.min, b.min, u), lerp(a.max, b.max, u)];
}

/** 그 시각에 보여 줄 실제 데이터 단계. 꺼져 있으면 물체에 저장된 단계. */
export function dataStep(dataTime: DataTime, t: number, count: number, own: number): number {
  if (count <= 1) return 0;
  if (!dataTime.enabled) return Math.min(Math.max(own, 0), count - 1);
  const start = Math.min(dataTime.start_step, count - 1);
  const index = start + Math.floor(t * dataTime.steps_per_second + EPS);
  if (index <= count - 1) return index;
  if (dataTime.loop) return start + ((index - start) % (count - start));
  return count - 1;
}

/**
 * 시각 t 의 장면(미리 보기용). 원래 장면은 바꾸지 않는다.
 * counts: 물체마다 데이터 단계 수. members: 시계열 물체의 단계별 데이터셋 번호(단계가 바뀌면 보여 줄 파일도 바뀐다).
 */
export function evaluateScene(scene: Scene, t: number, counts: Record<string, number>, members: Record<string, number[]> = {}): Scene {
  const anim = scene.animation;
  const tracks = new Map(anim.tracks.map((tr) => [tr.object_id, tr]));
  const objects = scene.objects.map((obj) => {
    const state = objectAt(tracks.get(obj.id), obj, t, anim.interpolation);
    const next: SceneObject = {
      ...obj,
      transform: { position: state.position, rotation: state.rotation, scale: state.scale },
      opacity: state.opacity,
      visible: state.visible,
    };
    const grow = growAt(tracks.get(obj.id), t, anim.interpolation);
    if (grow !== null) next.preview_grow = grow;
    if (obj.data) {
      const keyed = rangeAt(tracks.get(obj.id), t, anim.interpolation);
      const step = dataStep(anim.data_time, t, counts[obj.id] ?? 1, obj.data.time_index);
      const files = members[obj.id];
      next.data = {
        ...obj.data,
        time_index: step,
        ...(files && files[step] !== undefined ? { dataset_id: files[step] } : {}),
        ...(keyed ? { range: { mode: "custom" as const, min: keyed[0], max: keyed[1] } } : {}),
      };
    }
    return next;
  });
  return { ...scene, objects, camera: cameraAt(anim, t, scene.camera) };
}

/** 지운 물체의 트랙 · 입자 설정 없애기(서버가 없는 물체를 가리키는 트랙을 거부하므로). */
export function pruneAnimation(scene: Scene): Scene {
  const anim = scene.animation;
  if (!anim) return scene;
  const alive = new Set(scene.objects.map((o) => o.id));
  const tracks = anim.tracks.filter((tr) => alive.has(tr.object_id));
  const particles = anim.particles.filter((p) => alive.has(p.object_id));
  if (tracks.length === anim.tracks.length && particles.length === anim.particles.length) return scene;
  return { ...scene, animation: { ...anim, tracks, particles } };
}

/** 자막이 나타나고 사라지는 시간(초). 서버 app/render/captions.py 의 FADE 와 같다. */
export const CAPTION_FADE = 0.4;
export const CAPTION_DEFAULT_LENGTH = 3;

/** 시각 t 에 보이는 자막과 불투명도(서버 captions.active 와 같은 규칙). */
export function captionsAt(captions: Caption[], t: number): (Caption & { index: number; alpha: number })[] {
  const shown: (Caption & { index: number; alpha: number })[] = [];
  captions.forEach((c, index) => {
    if (c.visible === false || !(c.start <= t && t < c.end)) return; // 끈 자막은 빼고
    const fade = Math.min(CAPTION_FADE, (c.end - c.start) / 2);
    const alpha = fade <= 0 ? 1 : Math.min(1, (t - c.start) / fade, (c.end - t) / fade);
    shown.push({ ...c, index, alpha: Math.max(0, alpha) });
  });
  return shown;
}
