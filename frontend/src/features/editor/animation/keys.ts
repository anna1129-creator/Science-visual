import type { Animation, CameraKey, Dataset, GrowKey, ObjectKey, ObjectTrack, ParticleSetting, RangeKey, Scene, SceneObject, Series } from "@/lib/api/types";
import { snapTime } from "./evaluate";

/** 같은 시각(프레임 반 칸 안)의 키를 바꾸거나 새로 넣고 시각 순으로. */
function upsert<T extends { time: number }>(keys: T[], key: T, fps: number): T[] {
  const half = 0.5 / fps;
  return [...keys.filter((k) => Math.abs(k.time - key.time) > half), key].sort((a, b) => a.time - b.time);
}

function track(anim: Animation, objectId: string): ObjectTrack {
  return anim.tracks.find((t) => t.object_id === objectId) ?? { object_id: objectId, transform: [], color_range: [] };
}

function withTrack(anim: Animation, next: ObjectTrack): Animation {
  const others = anim.tracks.filter((t) => t.object_id !== next.object_id);
  const empty = next.transform.length === 0 && next.color_range.length === 0 && !next.grow?.length;
  return { ...anim, tracks: empty ? others : [...others, next] };
}

export function addCameraKey(anim: Animation, key: CameraKey): Animation {
  return { ...anim, camera: upsert(anim.camera, { ...key, time: snapTime(key.time, anim.fps) }, anim.fps) };
}

export function removeCameraKey(anim: Animation, time: number): Animation {
  return { ...anim, camera: anim.camera.filter((k) => k.time !== time) };
}

/** 물체의 지금 표시 상태를 키로. */
export function objectKey(obj: SceneObject, time: number): ObjectKey {
  return { time, ...obj.transform, opacity: obj.opacity, visible: obj.visible };
}

export function addObjectKey(anim: Animation, objectId: string, key: ObjectKey): Animation {
  const current = track(anim, objectId);
  return withTrack(anim, { ...current, transform: upsert(current.transform, { ...key, time: snapTime(key.time, anim.fps) }, anim.fps) });
}

export function removeObjectKey(anim: Animation, objectId: string, time: number): Animation {
  const current = track(anim, objectId);
  return withTrack(anim, { ...current, transform: current.transform.filter((k) => k.time !== time) });
}

export function addRangeKey(anim: Animation, objectId: string, key: RangeKey): Animation {
  const current = track(anim, objectId);
  return withTrack(anim, { ...current, color_range: upsert(current.color_range, { ...key, time: snapTime(key.time, anim.fps) }, anim.fps) });
}

export function removeRangeKey(anim: Animation, objectId: string, time: number): Animation {
  const current = track(anim, objectId);
  return withTrack(anim, { ...current, color_range: current.color_range.filter((k) => k.time !== time) });
}

export function addGrowKey(anim: Animation, objectId: string, key: GrowKey): Animation {
  const current = track(anim, objectId);
  return withTrack(anim, { ...current, grow: upsert(current.grow ?? [], { ...key, time: snapTime(key.time, anim.fps) }, anim.fps) });
}

export function removeGrowKey(anim: Animation, objectId: string, time: number): Animation {
  const current = track(anim, objectId);
  return withTrack(anim, { ...current, grow: (current.grow ?? []).filter((k) => k.time !== time) });
}

export function setParticles(anim: Animation, objectId: string, setting: ParticleSetting | null): Animation {
  const others = anim.particles.filter((p) => p.object_id !== objectId);
  return { ...anim, particles: setting ? [...others, setting] : others };
}

/** 가장 늦은 키 시각(길이를 그보다 짧게 할 수 없다). */
export function lastKeyTime(anim: Animation): number {
  const times = [...anim.camera.map((k) => k.time), ...anim.tracks.flatMap((t) => [...t.transform, ...t.color_range, ...(t.grow ?? [])].map((k) => k.time))];
  return times.length ? Math.max(...times) : 0;
}

/** 물체마다 데이터 단계 수(시계열 · CSV 시각). */
export function stepCounts(scene: Scene, datasets: Dataset[], series: Series[]): Record<string, number> {
  const byDataset = new Map(datasets.map((d) => [d.id, d]));
  const bySeries = new Map(series.map((s) => [s.id, s]));
  const counts: Record<string, number> = {};
  for (const obj of scene.objects) {
    if (!obj.data) continue;
    if (obj.data.series_id) counts[obj.id] = bySeries.get(obj.data.series_id)?.dataset_ids.length ?? 1;
    else counts[obj.id] = byDataset.get(obj.data.dataset_id)?.display?.time_steps?.values.length ?? 1;
  }
  return counts;
}

/** 시계열 물체마다 단계별 데이터셋 번호. */
export function seriesMembers(scene: Scene, series: Series[]): Record<string, number[]> {
  const bySeries = new Map(series.map((s) => [s.id, s]));
  const out: Record<string, number[]> = {};
  for (const obj of scene.objects) {
    const found = obj.data?.series_id ? bySeries.get(obj.data.series_id) : undefined;
    if (found) out[obj.id] = found.dataset_ids;
  }
  return out;
}
