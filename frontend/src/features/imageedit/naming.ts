/** 요소와 색을 사람이 부르는 이름으로: "파란 선", "빨간 점 12개". 레이어 칸 · 디자인 예시에서 쓴다. */
import type { MessageKey } from "@/i18n/messages";
import type { Layer } from "./types";

type T = (key: MessageKey, params?: Record<string, unknown>) => string;

/** #rrggbb → 색 이름 키(cn.*)와 밝기(연한 · 진한). */
export function colorKey(hex: string): { key: string; shade: "light" | "dark" | null } {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, c = max - min;
  if (c < 0.07) {
    if (l > 0.96) return { key: "white", shade: null };
    if (l < 0.12) return { key: "black", shade: null };
    return { key: "gray", shade: l > 0.78 ? "light" : l < 0.35 ? "dark" : null };
  }
  const h = ((max === r ? (g - b) / c : max === g ? (b - r) / c + 2 : (r - g) / c + 4) * 60 + 360) % 360;
  const s = c / (1 - Math.abs(2 * l - 1) || 1);
  const name = h < 15 || h >= 345 ? (l > 0.72 ? "pink" : s < 0.45 && l < 0.5 ? "brown" : "red")
    : h < 42 ? (l < 0.38 || (s < 0.5 && l < 0.55) ? "brown" : "orange")
    : h < 68 ? (l < 0.36 ? "olive" : "yellow")
    : h < 95 ? "lime" : h < 160 ? "green" : h < 193 ? "teal"
    : h < 217 ? (l > 0.52 ? "sky" : "blue") : h < 250 ? (l < 0.27 ? "navy" : "blue")
    : h < 290 ? "purple" : l > 0.6 ? "pink" : "magenta";
  const plain = name === "navy" || name === "brown" || name === "olive" || name === "pink";
  return { key: name, shade: l > 0.8 ? "light" : l < 0.28 && !plain ? "dark" : null };
}

export function colorName(hex: string, t: T): string {
  const { key, shade } = colorKey(hex);
  const name = t(`cn.${key}` as MessageKey);
  return shade ? t(`cn.${shade}` as MessageKey, { name }) : name;
}

/** 요소의 주된 색: 칠한 모양은 칠 색, 나머지는 선 · 글자 색. 그림 조각은 없음. */
export function mainColor(layer: Layer): string | null {
  if ("fill" in layer && layer.fill) return layer.fill.toLowerCase();
  return "color" in layer ? layer.color.toLowerCase() : null;
}

/** 패스가 몇 조각인지(점 무리는 점마다 M 하나). */
export const pieces = (d: string) => (d.match(/M/g) ?? []).length;

/** 레이어 칸에 보일 이름: 사용자가 붙인 이름 → 글자 내용 → 색과 종류. */
export function layerTitle(layer: Layer, t: T): string {
  if (layer.name) return layer.name;
  if (layer.kind === "text") return layer.text.replace(/\s+/g, " ").trim().slice(0, 60) || t("ie.kind.text");
  if (layer.kind === "image") return t(`ie.image.${layer.role}` as MessageKey);
  const color = mainColor(layer);
  let kind = t(`ie.kind.${layer.kind}` as MessageKey);
  if (layer.kind === "path") {
    const n = pieces(layer.d);
    kind = n > 1 ? t("ie.pathMany", { count: n }) : layer.fill ? t("ie.kind.path") : t("ie.pathLine");
  }
  return color ? t("ie.layerTitle", { color: colorName(color, t), kind }) : kind;
}
