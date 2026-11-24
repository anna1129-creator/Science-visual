import { analyses, datasets } from "@/lib/api/endpoints";
import type { Component, Dataset, Derivation } from "@/lib/api/types";

export type SourceKind = "mesh" | "points" | "lines" | "glyphs" | "volume";

/** 화면에 그릴 데이터를 어디서 받는지(데이터셋 · CSV 한 시각 · 계산 결과). */
export interface DisplaySource {
  key: string;
  kind: SourceKind;
  positions: () => Promise<ArrayBuffer>;
  triangles: (() => Promise<ArrayBuffer>) | null;
  segments: (() => Promise<ArrayBuffer>) | null;
  values: (index: number, component: Component) => Promise<ArrayBuffer>;
  volume: (() => Promise<ArrayBuffer>) | null;
}

export interface RawGeometry {
  positions: Float32Array;
  triangles: Uint32Array | null;
  segments: Uint32Array | null;
}

const shapes = new Map<string, Promise<RawGeometry>>();
const values = new Map<string, Promise<Float32Array>>();
const volumes = new Map<string, Promise<Float32Array>>();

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

/** 데이터셋 표시(CSV 여러 시각이면 그 시각만). 다시 파생되면 derived_at 이 바뀌어 새로 받는다. */
export function datasetSource(dataset: Dataset, timeIndex = 0): DisplaySource | null {
  const display = dataset.display;
  if (dataset.status !== "ready" || !display || (display.kind !== "mesh" && display.kind !== "points")) return null;
  const step = display.time_steps ? Math.min(timeIndex, display.time_steps.values.length - 1) : 0;
  const get = async (p: Promise<{ buffer: ArrayBuffer }>) => (await p).buffer;
  return {
    key: `d${dataset.id}:${display.derived_at}:t${step}`,
    kind: display.kind,
    positions: () => get(datasets.positions(dataset.id, step)),
    triangles: display.kind === "mesh" ? () => get(datasets.triangles(dataset.id)) : null,
    segments: null,
    values: (index, component) => get(datasets.values(dataset.id, index, component, step)),
    volume: null,
  };
}

/** 계산 결과 표시. */
export function derivationSource(derivation: Derivation): DisplaySource | null {
  const display = derivation.display;
  if (derivation.status !== "ready" || !display || display.kind === "empty") return null;
  const get = async (p: Promise<{ buffer: ArrayBuffer }>) => (await p).buffer;
  return {
    key: `a${derivation.id}:${display.derived_at}`,
    kind: display.kind,
    positions: () => get(analyses.positions(derivation.id)),
    triangles: display.kind === "mesh" ? () => get(analyses.triangles(derivation.id)) : null,
    segments: display.kind === "lines" ? () => get(analyses.segments(derivation.id)) : null,
    values: (index, component) => get(analyses.values(derivation.id, index, component)),
    volume: display.kind === "volume" ? () => get(analyses.volume(derivation.id)) : null,
  };
}

/** 좌표 · 삼각형 · 선분. */
export function loadGeometry(source: DisplaySource): Promise<RawGeometry> {
  return remember(shapes, source.key, async () => {
    const [positions, triangles, segments] = await Promise.all([
      source.positions(),
      source.triangles ? source.triangles() : Promise.resolve(null),
      source.segments ? source.segments() : Promise.resolve(null),
    ]);
    return {
      positions: new Float32Array(positions),
      triangles: triangles ? new Uint32Array(triangles) : null,
      segments: segments ? new Uint32Array(segments) : null,
    };
  });
}

/** 변수 값(성분 하나 · 크기 · 전체). */
export function loadValues(source: DisplaySource, index: number, component: Component): Promise<Float32Array> {
  return remember(values, `${source.key}:${index}:${component}`, async () => new Float32Array(await source.values(index, component)));
}

/** 볼륨 격자 값. */
export function loadVolume(source: DisplaySource): Promise<Float32Array> {
  return remember(volumes, source.key, async () => new Float32Array(await source.volume!()));
}
