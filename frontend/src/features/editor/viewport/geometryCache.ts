import { datasets } from "@/lib/api/endpoints";
import type { Component, Dataset } from "@/lib/api/types";

export interface RawGeometry {
  positions: Float32Array;
  triangles: Uint32Array | null;
}

const geometries = new Map<string, Promise<RawGeometry>>();
const values = new Map<string, Promise<Float32Array>>();

function remember<T>(map: Map<string, Promise<T>>, key: string, load: () => Promise<T>): Promise<T> {
  const hit = map.get(key);
  if (hit) return hit;
  const promise = load().catch((e) => {
    map.delete(key);
    throw e;
  });
  map.set(key, promise);
  return promise;
}

/** 캐시 키. 다시 파생되면 derived_at 이 바뀌어 새로 받는다. */
export function displayKey(dataset: Dataset): string {
  return `${dataset.id}:${dataset.display?.derived_at ?? "none"}`;
}

/** 좌표(원점 기준)와 삼각형. */
export function loadGeometry(dataset: Dataset): Promise<RawGeometry> {
  return remember(geometries, displayKey(dataset), async () => {
    const pos = await datasets.positions(dataset.id);
    const positions = new Float32Array(pos.buffer);
    if (dataset.display?.kind !== "mesh") return { positions, triangles: null };
    const tri = await datasets.triangles(dataset.id);
    return { positions, triangles: new Uint32Array(tri.buffer) };
  });
}

/** 변수 값(성분 하나 또는 크기). */
export function loadValues(dataset: Dataset, index: number, component: Component): Promise<Float32Array> {
  return remember(values, `${displayKey(dataset)}:${index}:${component}`, async () => {
    const res = await datasets.values(dataset.id, index, component);
    return new Float32Array(res.buffer);
  });
}
