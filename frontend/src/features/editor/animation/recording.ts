import type { CameraKey, ObjectKey, ObjectTrack, Scene, Vec3 } from "@/lib/api/types";

/** 녹화 한 순간: 녹화 시작부터 초, 카메라, 물체마다 위치 · 회전(도) · 크기. */
export interface Sample {
  t: number;
  camera: { position: Vec3; target: Vec3; fov: number };
  objects: Record<string, { position: Vec3; rotation: Vec3; scale: Vec3 }>;
}

export const SAMPLE_HZ = 15;
export const MAX_SECONDS = 120;

/**
 * 키 줄이기(Ramer–Douglas–Peucker): 앞뒤 키를 직선으로 이었을 때 어느 칸이든 허용치(tol[칸])보다 벗어나는 점만 남긴다.
 * 손으로 움직인 길이 거의 그대로 남으면서 키 수가 크게 준다. 돌려주는 것은 남길 점의 번호(처음 · 끝 포함, 오름차순).
 */
export function simplify(times: number[], values: number[][], tol: number[]): number[] {
  const n = times.length;
  if (n <= 2) return [...Array(n).keys()];
  const keep = new Set([0, n - 1]);
  const stack: [number, number][] = [[0, n - 1]];
  while (stack.length) {
    const [a, b] = stack.pop()!;
    let worst = -1;
    let worstErr = 1;
    for (let i = a + 1; i < b; i++) {
      const f = (times[i] - times[a]) / (times[b] - times[a] || 1);
      let err = 0;
      for (let k = 0; k < tol.length; k++) {
        const line = values[a][k] + (values[b][k] - values[a][k]) * f;
        err = Math.max(err, Math.abs(values[i][k] - line) / (tol[k] || 1e-9));
      }
      if (err > worstErr) {
        worstErr = err;
        worst = i;
      }
    }
    if (worst >= 0) {
      keep.add(worst);
      stack.push([a, worst], [worst, b]);
    }
  }
  return [...keep].sort((x, y) => x - y);
}

const moved = (values: number[][], tol: number[]) => values.some((v) => v.some((x, k) => Math.abs(x - values[0][k]) > tol[k]));
const round = (v: number[]) => v.map((x) => Number(x.toFixed(6))) as Vec3;

/** 장면 크기(대략 반지름)에 맞춘 허용치: 위치 0.5%, 회전 1°, 크기 0.5%, 시야각 0.5°. */
function tolerances(size: number) {
  const p = Math.max(size, 1e-6) * 0.005;
  return { camera: [p, p, p, p, p, p, 0.5], object: [p, p, p, 1, 1, 1, 0.005, 0.005, 0.005] };
}

export interface Recorded {
  camera: CameraKey[];
  tracks: { object_id: string; transform: ObjectKey[] }[];
  seconds: number;
}

/** 녹화 → 키프레임(t0 = 타임라인에서 녹화를 시작한 시각). 움직이지 않은 카메라 · 물체는 키를 만들지 않는다. */
export function toKeys(samples: Sample[], t0: number, size: number, scene: Scene): Recorded {
  if (samples.length < 2) return { camera: [], tracks: [], seconds: 0 };
  const tol = tolerances(size);
  const times = samples.map((s) => t0 + s.t);
  const time = (i: number) => Number(times[i].toFixed(3));
  const cam = samples.map((s) => [...s.camera.position, ...s.camera.target, s.camera.fov]);
  const camera: CameraKey[] = moved(cam, tol.camera)
    ? simplify(times, cam, tol.camera).map((i) => ({ time: time(i), position: round(cam[i].slice(0, 3)), target: round(cam[i].slice(3, 6)), fov: Number(cam[i][6].toFixed(3)) }))
    : [];
  const tracks: Recorded["tracks"] = [];
  for (const object of scene.objects) {
    if (!samples.every((s) => s.objects[object.id])) continue;
    const vals = samples.map((s) => {
      const o = s.objects[object.id];
      return [...o.position, ...o.rotation, ...o.scale];
    });
    if (!moved(vals, tol.object)) continue;
    const transform = simplify(times, vals, tol.object).map((i) => ({
      time: time(i), position: round(vals[i].slice(0, 3)), rotation: round(vals[i].slice(3, 6)), scale: round(vals[i].slice(6, 9)),
      opacity: object.opacity, visible: object.visible,
    }));
    tracks.push({ object_id: object.id, transform });
  }
  return { camera, tracks, seconds: samples[samples.length - 1].t };
}

/** 녹화한 키를 장면 타임라인에 넣는다: 그 구간(t0 ~ 끝)에 있던 같은 종류의 키는 바꾸고, 길이가 모자라면 늘린다. */
export function mergeRecording(scene: Scene, rec: Recorded, t0: number): Scene {
  const end = t0 + rec.seconds;
  const outside = <K extends { time: number }>(keys: K[]) => keys.filter((k) => k.time < t0 - 1e-6 || k.time > end + 1e-6);
  const byTime = <K extends { time: number }>(keys: K[]) => [...keys].sort((a, b) => a.time - b.time);
  const anim = scene.animation;
  const tracks: ObjectTrack[] = anim.tracks.map((tr) => {
    const r = rec.tracks.find((x) => x.object_id === tr.object_id);
    return r ? { ...tr, transform: byTime([...outside(tr.transform), ...r.transform]) } : tr;
  });
  for (const r of rec.tracks) {
    if (!tracks.some((tr) => tr.object_id === r.object_id)) tracks.push({ object_id: r.object_id, transform: r.transform, color_range: [], grow: [], spin: null });
  }
  return {
    ...scene,
    animation: {
      ...anim,
      duration: Math.max(anim.duration, Number(end.toFixed(3))),
      camera: rec.camera.length ? byTime([...outside(anim.camera), ...rec.camera]) : anim.camera,
      tracks,
    },
  };
}
