import type { ChiralStructure, ComposedPart, ComposedStructure, ComposedValue } from "@/lib/api/types";

/** 조립 구조이면 그 모양으로(아니면 null). 장면에는 다른 모형과 같은 칸(shape.chiral)에 들어 있다. */
export const asComposed = (structure: ChiralStructure | null | undefined): ComposedStructure | null =>
  structure?.model === "composed" ? (structure as unknown as ComposedStructure) : null;

export const asStructure = (composed: ComposedStructure): ChiralStructure => composed as unknown as ChiralStructure;

/** 값 바꾸기. 사람이 바꾼 값은 논문 값이 아니므로 근거 표시를 '직접 정함'으로 바꾼다(문장과 쪽은 비교하게 남김). */
export const withValue = (s: ComposedStructure, name: string, value: number): ComposedStructure => ({
  ...s,
  values: s.values.map((v) => (v.name === name && v.value !== value ? { ...v, value, basis: "user" } : v)),
});

export const withPart = (s: ComposedStructure, id: string, patch: Partial<ComposedPart>): ComposedStructure => ({
  ...s,
  parts: s.parts.map((p) => (p.id === id ? ({ ...p, ...patch } as ComposedPart) : p)),
});

export const isShown = (s: ComposedStructure, id: string) => s.show === null || s.show.includes(id);

/** 부품 보이기 · 숨기기. 모두 보이면 null, 마지막 하나는 숨기지 않는다(빈 모양이 되지 않게). */
export function withShown(s: ComposedStructure, id: string, on: boolean): ComposedStructure {
  const ids = s.parts.map((p) => p.id);
  const next = ids.filter((i) => (i === id ? on : isShown(s, i)));
  return next.length ? { ...s, show: next.length === ids.length ? null : next } : s;
}

/** 부품 지우기. 다른 부품이 이 부품을 씌우고 있거나 하나 남았으면 지우지 않는다. */
export function canRemove(s: ComposedStructure, id: string): boolean {
  return s.parts.length > 1 && !s.parts.some((p) => (p.coat as { of?: string } | null | undefined)?.of === id);
}
export const withoutPart = (s: ComposedStructure, id: string): ComposedStructure => {
  if (!canRemove(s, id)) return s;
  const parts = s.parts.filter((p) => p.id !== id);
  const show = s.show?.filter((i) => i !== id) ?? null;
  return { ...s, parts, show: show?.length ? show : null };
};

const SHAPE_KEYS = ["solid", "coat", "join", "cuts", "within", "hollow", "repeats"] as const;

/** 부품의 모양 칸만 글로(비어 있는 칸은 뺌). 자유롭게 고칠 때 쓴다. */
export const shapeText = (part: ComposedPart): string =>
  JSON.stringify(Object.fromEntries(SHAPE_KEYS.filter((k) => filled(part[k])).map((k) => [k, trim(part[k])])), null, 2);

const filled = (v: unknown) => v !== null && v !== undefined && !(Array.isArray(v) && !v.length) && !(typeof v === "object" && !Array.isArray(v) && !Object.keys(v as object).length);

/** 기본값뿐인 칸을 뺀다(글이 짧아지게). */
function trim(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(trim);
  if (!v || typeof v !== "object") return v;
  const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
  return Object.fromEntries(Object.entries(v).filter(([k, x]) => filled(x)
    && !(k === "position" && same(x, [0, 0, 0])) && !(k === "axis" && same(x, [0, 1, 0])) && !(k === "spin" && x === 0)).map(([k, x]) => [k, trim(x)]));
}

/** 고친 글 → 부품(모양 칸을 통째로 바꿈). JSON 이 아니면 null. 값이 맞는지는 서버가 검사한다. */
export function withShapeText(part: ComposedPart, text: string): ComposedPart | null {
  try {
    const shape = JSON.parse(text) as Record<string, unknown>;
    if (!shape || typeof shape !== "object" || Array.isArray(shape)) return null;
    const rest = Object.fromEntries(Object.entries(part).filter(([k]) => !(SHAPE_KEYS as readonly string[]).includes(k)));
    return { ...rest, ...Object.fromEntries(SHAPE_KEYS.filter((k) => k in shape).map((k) => [k, shape[k]])) } as ComposedPart;
  } catch {
    return null;
  }
}

/** 값이 식에 쓰이는 부품 이름들(값을 바꾸면 무엇이 달라지는지 보여 준다). */
export function usedBy(s: ComposedStructure, value: ComposedValue): string[] {
  const word = new RegExp(`(^|[^a-z0-9_])${value.name}([^a-z0-9_]|$)`);
  const texts = (v: unknown): string[] => (typeof v === "string" ? [v] : Array.isArray(v) ? v.flatMap(texts) : v && typeof v === "object" ? Object.values(v).flatMap(texts) : []);
  return s.parts.filter((p) => SHAPE_KEYS.some((k) => texts(p[k]).some((t) => word.test(t)))).map((p) => p.label || p.id);
}
