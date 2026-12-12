/** 그리기 모양(포토샵 옵션 막대의 값): 새 레이어에 쓰고, 고른 레이어에도 바로 적용한다. */
import type { ShapePreset } from "./pathData";
import type { Tool } from "./Stage";
import type { FontKey, Layer } from "./types";

export interface Style {
  color: string;
  width: number;
  head: number;
  dash: boolean;
  both: boolean;
  size: number;
  font: FontKey;
  bold: boolean;
  italic: boolean;
  fill: string | null;
  background: string | null;
  opacity: number;
  /** 도형 도구가 그릴 모양. */
  shape: ShapePreset;
}
export type StyleKey = keyof Style;

/** 레이어 종류마다 옵션 막대에 보이는 칸. */
export const STYLE_KEYS: Record<Layer["kind"], StyleKey[]> = {
  text: ["color", "size", "font", "bold", "italic", "background", "opacity"],
  line: ["color", "width", "dash", "opacity"],
  arrow: ["color", "width", "head", "dash", "both", "opacity"],
  rect: ["color", "width", "fill", "opacity"],
  ellipse: ["color", "width", "fill", "opacity"],
  path: ["color", "width", "dash", "fill", "opacity"],
  scale_bar: ["color", "opacity"],
  inset: ["color", "width", "opacity"],
  image: ["opacity"],
};

/** 도구 → 그 도구가 만드는 레이어 종류. */
export const TOOL_KIND: Partial<Record<Tool, Layer["kind"]>> = {
  text: "text", label: "text", arrow: "arrow", line: "line", rect: "rect", ellipse: "ellipse", scale_bar: "scale_bar", inset: "inset", pen: "path", shape: "path",
};

/** 그림 크기에 맞춘 처음 값(작은 쪽 길이 기준). */
export function defaultStyle(unit: number): Style {
  const width = Math.max(2, Math.round(unit / 200));
  return { color: "#000000", width, head: width * 5, dash: false, both: false, size: Math.max(12, Math.round(unit / 18)), font: "sans",
    bold: false, italic: false, fill: null, background: null, opacity: 1, shape: "triangle" };
}

/** 레이어에 모양 값 하나 넣기(그 종류에 없는 칸이면 그대로). */
export function withStyle(layer: Layer, key: StyleKey, value: Style[StyleKey]): Layer {
  if (!STYLE_KEYS[layer.kind].includes(key)) return layer;
  return { ...layer, [key]: value } as Layer;
}

/** 옵션 막대에 보일 칸: 종류를 섞어 골랐으면 모두에 있는 칸 + 색 · 불투명도(색이 없는 사진은 세지 않음). 순서는 Style 순서. */
export function visibleKeys(kinds: Layer["kind"][]): StyleKey[] {
  const order: StyleKey[] = ["color", "width", "head", "dash", "both", "size", "font", "bold", "italic", "fill", "background", "opacity"];
  const styled = kinds.filter((k) => k !== "image");
  return order.filter((key) => (key === "color" || key === "opacity" ? kinds.some((k) => STYLE_KEYS[k].includes(key)) : styled.length > 0 && styled.every((k) => STYLE_KEYS[k].includes(key))));
}

/** 옵션 막대에 보일 값: 고른 첫 레이어에 있으면 그 값, 아니면 기본 모양. */
export function styleValue(layers: Layer[], style: Style, key: StyleKey): Style[StyleKey] {
  const owner = layers.find((l) => STYLE_KEYS[l.kind].includes(key));
  return owner ? ((owner as unknown as Record<string, Style[StyleKey]>)[key] ?? style[key]) : style[key];
}
