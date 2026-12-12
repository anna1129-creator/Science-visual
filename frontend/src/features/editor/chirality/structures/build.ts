import { useEffect, useState, useSyncExternalStore } from "react";
import { chiral } from "@/lib/api/endpoints";
import type { ChiralBuild, ChiralStructure } from "@/lib/api/types";

const LIMIT = 40;
const cache = new Map<string, Promise<ChiralBuild>>();
let waiting = 0;
const listeners = new Set<() => void>();
const count = (by: number) => {
  waiting += by;
  listeners.forEach((f) => f());
};

/** 지금 계산 중인 모양 수(화면이 비어 보이는 동안 안내하려고). */
export const useWaitingBuilds = () => useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, () => waiting, () => 0);

/** 칸 순서와 상관없는 같은 열쇠. */
export function buildKey(structure: ChiralStructure): string {
  return JSON.stringify(Object.keys(structure).sort().map((k) => [k, structure[k]]));
}

/** 서버에서 모양 받기(같은 설정은 한 번만, 최근 40개 기억). 화면 · 속성 칸이 같은 결과를 나눠 쓴다. */
export function fetchBuild(structure: ChiralStructure): Promise<ChiralBuild> {
  const key = buildKey(structure);
  const found = cache.get(key);
  if (found) {
    cache.delete(key);
    cache.set(key, found);
    return found;
  }
  count(1);
  const promise = chiral.build(structure).catch((error) => {
    cache.delete(key);
    throw error;
  }).finally(() => count(-1));
  cache.set(key, promise);
  while (cache.size > LIMIT) cache.delete(cache.keys().next().value as string);
  return promise;
}

/** 모양 결과. 새 값을 받는 동안에는 앞 결과를 그대로 보여 준다(깜빡임 없음). */
export function useChiralBuild(structure: ChiralStructure | null | undefined): { build: ChiralBuild | null; error: unknown; loading: boolean } {
  const key = structure ? buildKey(structure) : "";
  const [state, setState] = useState<{ key: string; build: ChiralBuild | null; error: unknown }>({ key: "", build: null, error: null });
  useEffect(() => {
    if (!structure) return;
    let alive = true;
    fetchBuild(structure).then(
      (build) => alive && setState({ key, build, error: null }),
      (error) => alive && setState((s) => ({ key, build: s.build, error })),
    );
    return () => {
      alive = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { build: state.build, error: state.key === key ? state.error : null, loading: Boolean(structure) && state.key !== key };
}

const LITTLE = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

function bytes(b64: string): Uint8Array {
  const text = atob(b64);
  const out = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i += 1) out[i] = text.charCodeAt(i);
  return out;
}

/** base64(작은 끝 순서 float32) → Float32Array. */
export function decodeFloat32(b64: string): Float32Array {
  const raw = bytes(b64);
  if (LITTLE) return new Float32Array(raw.buffer, raw.byteOffset, raw.byteLength / 4);
  const view = new DataView(raw.buffer);
  return Float32Array.from({ length: raw.byteLength / 4 }, (_, i) => view.getFloat32(i * 4, true));
}

/** base64(작은 끝 순서 uint32) → Uint32Array. */
export function decodeUint32(b64: string): Uint32Array {
  const raw = bytes(b64);
  if (LITTLE) return new Uint32Array(raw.buffer, raw.byteOffset, raw.byteLength / 4);
  const view = new DataView(raw.buffer);
  return Uint32Array.from({ length: raw.byteLength / 4 }, (_, i) => view.getUint32(i * 4, true));
}
