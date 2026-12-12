import { useEffect, useState } from "react";
import type { MessageKey, Params } from "@/i18n/messages";
import { chiral } from "@/lib/api/endpoints";
import type { ChiralCatalog, ChiralField, ChiralModel, ChiralModelInfo, ChiralPreset, ChiralSource, ChiralStructure, Material, SceneObject } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";

let pending: Promise<ChiralCatalog> | null = null;

/** 모양 목록(서버에서 한 번 읽고 기억). 실패하면 다음에 다시 읽는다. */
export function loadCatalog(): Promise<ChiralCatalog> {
  if (!pending) {
    pending = chiral.catalog().catch((error) => {
      pending = null;
      throw error;
    });
  }
  return pending;
}

export function useChiralCatalog(): { catalog: ChiralCatalog | null; error: unknown } {
  const [state, setState] = useState<{ catalog: ChiralCatalog | null; error: unknown }>({ catalog: null, error: null });
  useEffect(() => {
    let alive = true;
    loadCatalog().then(
      (catalog) => alive && setState({ catalog, error: null }),
      (error) => alive && setState({ catalog: null, error }),
    );
    return () => {
      alive = false;
    };
  }, []);
  return state;
}

export function modelInfo(catalog: ChiralCatalog | null, model: ChiralModel | undefined): ChiralModelInfo | null {
  return catalog?.models.find((m) => m.model === model) ?? null;
}

/** 손잡이 칸(서버 schemas.HAND_FIELD 와 같다). 원편광만 helicity. */
export const HAND_FIELDS: Record<ChiralModel, { field: string; values: [string, string] }> = {
  particle_helix: { field: "handedness", values: ["right", "left"] },
  helicoid: { field: "handedness", values: ["right", "left"] },
  nanocrystal: { field: "handedness", values: ["right", "left"] },
  rod_stack: { field: "handedness", values: ["right", "left"] },
  gammadion: { field: "handedness", values: ["right", "left"] },
  helix_array: { field: "handedness", values: ["right", "left"] },
  ciss_device: { field: "handedness", values: ["right", "left"] },
  cpl_beam: { field: "helicity", values: ["positive", "negative"] },
  composed: { field: "handedness", values: ["right", "left"] },
};

export type Check = MessageKey | { key: MessageKey; params: Params } | null;

/** 서버 범위 그대로의 검사. 틀리면 허용 범위를 글로 보여 준다. */
export function checkValue(field: ChiralField, value: number): Check {
  if (!Number.isFinite(value)) return "inspector.invalidNumber";
  if (field.type === "integer" && !Number.isInteger(value)) return "chiral.mustBeInteger";
  const outside =
    (field.min !== undefined && value < field.min) ||
    (field.exclusive_min !== undefined && value <= field.exclusive_min) ||
    (field.max !== undefined && value > field.max) ||
    (field.exclusive_max !== undefined && value >= field.exclusive_max);
  return outside ? { key: "chiral.outOfRange", params: { range: rangeText(field) } } : null;
}

/** "0 < 값 ≤ 500" 같은 허용 범위 글. */
export function rangeText(field: ChiralField): string {
  const low = field.exclusive_min !== undefined ? `${formatNumber(field.exclusive_min, 6)} <` : field.min !== undefined ? `${formatNumber(field.min, 6)} ≤` : "";
  const high = field.exclusive_max !== undefined ? `< ${formatNumber(field.exclusive_max, 6)}` : field.max !== undefined ? `≤ ${formatNumber(field.max, 6)}` : "";
  return [low, "x", high].filter(Boolean).join(" ");
}

/** 미끄럼 막대 범위: 허용 범위는 넓으니 기본값 · 지금 값 둘레로 좁힌다. */
export function sliderRange(field: ChiralField, value: number): { min: number; max: number; step: number } {
  const low = field.min ?? field.exclusive_min ?? 0;
  const base = Math.max(Math.abs(Number(field.default) || 1), Math.abs(value));
  const high = Math.min(field.max ?? field.exclusive_max ?? base * 4, Math.max(base * 4, low + 1));
  const step = field.type === "integer" ? 1 : Math.max((high - low) / 400, 1e-6);
  return { min: low, max: high, step };
}

/** 값 · 출처 비교: 출처가 없음 / 같음 / 다름. */
export function sourceState(value: unknown, source: ChiralSource | undefined): "none" | "match" | "differs" {
  if (!source) return "none";
  if (source.value === undefined || source.value === null) return "match";
  if (typeof value === "number" && typeof source.value === "number") {
    return Math.abs(value - source.value) <= 1e-9 * Math.max(1, Math.abs(source.value)) ? "match" : "differs";
  }
  return value === source.value ? "match" : "differs";
}

/** 견본 적용: 값은 견본 그대로, 출처는 인용 + 논문에 없는 값은 'unstated' 로. */
export function applyPreset(preset: ChiralPreset): { chiral: ChiralStructure; sources: Record<string, ChiralSource> } {
  const sources: Record<string, ChiralSource> = { ...preset.sources };
  for (const name of preset.unstated) {
    sources[name] = { kind: "unstated", value: preset.structure[name], label: preset.reference, page: null, quote: null, note: null };
  }
  return { chiral: { ...preset.structure }, sources };
}

/** 금속 화면 색 = 측정 n, k 의 수직 입사 반사율(서버 app/chiral/optics.py, 테스트로 같은지 확인). */
export const METAL_LOOK: Record<string, Material> = {
  Au: { base_color: "#fae6ab", roughness: 0.28, metalness: 1 },
  Ag: { base_color: "#fefdfd", roughness: 0.25, metalness: 1 },
  Pd: { base_color: "#ddd9d3", roughness: 0.3, metalness: 1 },
  Pt: { base_color: "#d7d2ca", roughness: 0.3, metalness: 1 },
};
const PLAIN_LOOK: Record<string, Material> = {
  ciss_device: { base_color: "#d6a53e", roughness: 0.3, metalness: 1 },
  cpl_beam: { base_color: "#ffcf5a", roughness: 0.5, metalness: 0 },
};

/** 보기 좋은 기본 재질(표시용 색, 계산과 무관). */
export function lookFor(structure: ChiralStructure): Material {
  const metal = typeof structure.material === "string" ? METAL_LOOK[structure.material] : undefined;
  return { ...(metal ?? PLAIN_LOOK[structure.model] ?? METAL_LOOK.Au) };
}

/** 금속을 바꿀 때 사용자가 색을 바꾸지 않았으면 새 금속 색으로. */
export function materialAfterChange(object: SceneObject, before: ChiralStructure, after: ChiralStructure): Material {
  const old = lookFor(before);
  const m = object.material;
  const untouched = m.base_color === old.base_color && m.roughness === old.roughness && m.metalness === old.metalness;
  return untouched ? lookFor(after) : m;
}

/** 나란히 놓을 때 쓰는 대략의 폭(nm). */
export function chiralWidth(c: ChiralStructure): number {
  const n = (k: string) => Number(c[k]) || 0;
  switch (c.model) {
    case "particle_helix":
      return 2 * (n("helix_radius") + n("particle_diameter") / 2);
    case "helicoid":
      return n("edge");
    case "nanocrystal":
      return n("size");
    case "rod_stack":
      return n("length");
    case "gammadion":
    case "helix_array":
      return n("nx") * n("period");
    case "ciss_device":
      return n("columns") * n("spacing");
    case "cpl_beam":
      return 2 * n("amplitude");
    case "composed": // 크기는 만든 뒤에 안다(장면 크기로 담는다)
      return 0;
  }
}
