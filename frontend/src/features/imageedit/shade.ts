/** 명암으로 입체를 나타낸 무리(밝은 면 · 어두운 면이 한 묶음): 색을 바꿔도 밝고 어두운 차이는 그대로 둔다. */
import type { Layer } from "./types";

const rgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const hex = (c: number[]) => "#" + c.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");
const light = (h: string) => {
  const [r, g, b] = rgb(h);
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255;
};
const fillOf = (l: Layer) => (l.kind === "path" ? l.fill : null);

/** 한 묶음이고, 칠이 세 가지 이상이며 밝기 차이가 있는 것. */
export function isShaded(layers: Layer[]): boolean {
  const group = layers[0]?.group;
  if (!group || layers.some((l) => l.group !== group)) return false;
  const fills = [...new Set(layers.flatMap((l) => fillOf(l)?.toLowerCase() ?? []))];
  if (fills.length < 3) return false;
  const values = fills.map(light);
  return Math.max(...values) - Math.min(...values) > 0.12;
}

/** 이 무리의 제 색(밝기가 가운데인 칠). */
export function baseColor(layers: Layer[]): string {
  const fills = layers.flatMap((l) => fillOf(l)?.toLowerCase() ?? []).sort((a, b) => light(a) - light(b));
  return fills[Math.floor(fills.length / 2)] ?? "#808080";
}

/** 무리를 새 색으로: 제 색보다 어두운 만큼 검정 쪽으로, 밝은 만큼 흰색 쪽으로. */
export function reshade(layers: Layer[], color: string): (layer: Layer) => Layer {
  const base = light(baseColor(layers));
  const to = rgb(color);
  const turn = (old: string) => {
    const l = light(old);
    if (l <= base) return hex(to.map((v) => v * (base ? l / base : 1)));
    const t = (l - base) / (1 - base || 1);
    return hex(to.map((v) => v + (255 - v) * t));
  };
  return (layer) => (layer.kind === "path" ? { ...layer, color: turn(layer.color), fill: layer.fill && turn(layer.fill) } : layer);
}
