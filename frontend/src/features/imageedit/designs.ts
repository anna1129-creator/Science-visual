/**
 * 고른 요소의 디자인 예시(AI 없이 바로 계산): 색 · 굵기 · 칠 · 점선 · 모양 · 글꼴 · 패널 글자 꼴.
 * 예시를 고르면 고른 요소만 바뀌고, 그림의 나머지는 그대로다. 여러 개를 골랐으면 같은 규칙을 모두에 적용한다.
 */
import { ellipseD, formatPath, parsePath, pathBox, rectD, shapeD, type Seg, type ShapePreset } from "./pathData";
import { toPath, transformLayer } from "./transform";
import { layerBox } from "./geometry";
import { baseColor, isShaded, reshade } from "./shade";
import type { Layer, PathLayer } from "./types";

/** 색약에도 구분되는 8색(Okabe–Ito). 그림에 이미 쓴 색 다음에 쓴다. */
export const SAFE = ["#000000", "#0072b2", "#d55e00", "#009e73", "#cc79a7", "#e69f00", "#56b4e9", "#f0e442"];

/** 입체 그림에 대 볼 금속 색(금 · 은 · 구리). */
const METALS = ["#f9e6ac", "#d5dbe6", "#d08a5e"];

export type Variant = {
  key: string;
  /** i18n 키(ds.*)와 값. */
  label: string;
  params?: Record<string, string | number>;
  apply: (layer: Layer) => Layer;
};

const hexToRgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const rgbToHex = (c: number[]) => "#" + c.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");
/** 흰색 쪽으로 t 만큼(연한 칠). */
export const lighten = (h: string, t: number) => rgbToHex(hexToRgb(h).map((v) => v + (255 - v) * t));
export const gray = (h: string) => {
  const [r, g, b] = hexToRgb(h);
  const y = 0.299 * r + 0.587 * g + 0.114 * b;
  return rgbToHex([y, y, y]);
};
const same = (a: string | null | undefined, b: string | null | undefined) => (a ?? "").toLowerCase() === (b ?? "").toLowerCase();

/** 그림에서 쓰인 색(많이 쓴 순, 흰색 빼고). */
export function figurePalette(layers: Layer[]): string[] {
  const count = new Map<string, number>();
  for (const l of layers) {
    for (const c of [("color" in l ? l.color : null), ("fill" in l ? l.fill : null)]) {
      if (!c || same(c, "#ffffff")) continue;
      count.set(c.toLowerCase(), (count.get(c.toLowerCase()) ?? 0) + 1);
    }
  }
  return [...count.entries()].sort((a, b) => b[1] - a[1]).map(([c]) => c);
}

/** 이 요소에 대 볼 색들: 그림에 쓴 색 → 색약 안전 색, 지금 색은 빼고. seed 로 다음 묶음. */
export function candidateColors(current: string, palette: string[], seed: number, count = 4): string[] {
  const all = [...new Set([...palette, ...SAFE].map((c) => c.toLowerCase()))].filter((c) => !same(c, current));
  if (!all.length) return [];
  const start = (seed * count) % all.length;
  return Array.from({ length: Math.min(count, all.length) }, (_, i) => all[(start + i) % all.length]);
}

const stroked = (l: Layer): l is Extract<Layer, { width: number; color: string }> => "width" in l && "color" in l;

/** 색 바꾸기: 선 색과 칠을 같이(연한 칠이었으면 연하게). */
function recolor(l: Layer, c: string): Layer {
  if (l.kind === "text") return { ...l, color: c };
  if (l.kind === "path" || l.kind === "rect" || l.kind === "ellipse") {
    const fill = l.fill === null ? null : same(l.fill, l.color) ? c : lighten(c, 0.7);
    return { ...l, color: c, fill };
  }
  return "color" in l ? ({ ...l, color: c } as Layer) : l;
}

/** 하위 모양(M 으로 시작하는 묶음)마다 같은 상자에 새 도형으로(점 무리는 점마다, 도형 하나는 그 하나만). */
export function swapShape(l: Layer, shape: ShapePreset | "ellipse" | "rect"): Layer {
  const path = l.kind === "path" ? l : toPath(l);
  if (!path) return l;
  const groups: Seg[][] = [];
  for (const s of parsePath(path.d)) {
    if (s.c === "M") groups.push([s]);
    else groups[groups.length - 1]?.push(s);
  }
  const d = groups.map((g) => {
    if (g[g.length - 1]?.c !== "Z") return formatPath(g); // 열린 선은 그대로
    const b = pathBox(formatPath(g));
    return shape === "ellipse" ? ellipseD(b) : shape === "rect" ? rectD(b) : shapeD(shape, b);
  }).join(" ");
  return { ...path, d } satisfies PathLayer;
}

const closedShapes = (layers: Layer[]) =>
  layers.every((l) => l.kind === "rect" || l.kind === "ellipse" || (l.kind === "path" && parsePath(l.d).some((s) => s.c === "Z")));

const PANEL = /^\(?([a-zA-Z])[).]?$/;

/** 고른 요소들에 대 볼 예시(첫 요소의 종류 기준). 지금 모양과 똑같은 것은 뺀다. */
export function variantsFor(selected: Layer[], palette: string[], seed = 0): Variant[] {
  const first = selected[0];
  if (!first) return [];
  const out: Variant[] = [];
  const colorOf = "color" in first ? first.color : "#000000";
  const colors = candidateColors(colorOf, palette, seed);
  const push = (key: string, label: string, apply: Variant["apply"], params?: Variant["params"]) => out.push({ key, label, params, apply });

  if (first.kind === "text") {
    colors.slice(0, 3).forEach((c) => push(`color${c}`, "ds.color", (l) => recolor(l, c), { color: c }));
    const panel = PANEL.exec(first.text.trim());
    if (panel) {
      const ch = panel[1];
      for (const form of [ch.toLowerCase(), ch.toUpperCase(), `(${ch.toLowerCase()})`, `${ch.toUpperCase()}.`]) {
        push(`panel${form}`, "ds.panel", (l) => {
          if (l.kind !== "text") return l;
          const m = PANEL.exec(l.text.trim());
          if (!m) return l;
          return { ...l, text: form.replace(ch, /[A-Z]/.test(form) ? m[1].toUpperCase() : m[1].toLowerCase()), bold: true };
        }, { text: form });
      }
    }
    for (const font of ["sans", "arial", "serif"] as const) push(`font${font}`, `ds.font.${font}`, (l) => (l.kind === "text" ? { ...l, font } : l));
    push("bold", first.bold ? "ds.regular" : "ds.bold", (l) => (l.kind === "text" ? { ...l, bold: !first.bold } : l));
    push("italic", first.italic ? "ds.upright" : "ds.italic", (l) => (l.kind === "text" ? { ...l, italic: !first.italic } : l));
    push("bigger", "ds.bigger", (l) => (l.kind === "text" ? { ...l, size: Math.min(2000, l.size * 1.25) } : l));
    push("smaller", "ds.smaller", (l) => (l.kind === "text" ? { ...l, size: Math.max(4, l.size * 0.8) } : l));
    push("boxLight", "ds.boxLight", (l) => (l.kind === "text" ? { ...l, background: "#ffffff" } : l));
    push("boxDark", "ds.boxDark", (l) => (l.kind === "text" ? { ...l, background: "#1b1e23", color: "#ffffff" } : l));
    if (first.background) push("noBox", "ds.noBox", (l) => (l.kind === "text" ? { ...l, background: null } : l));
  } else if (first.kind === "line" || first.kind === "arrow") {
    colors.forEach((c) => push(`color${c}`, "ds.color", (l) => recolor(l, c), { color: c }));
    const head = (both: boolean, on: boolean) => (l: Layer): Layer => {
      if (l.kind !== "line" && l.kind !== "arrow") return l;
      const size = l.head || Math.max(8, l.width * 5);
      return on ? { ...l, kind: "arrow", head: size, both } : { ...l, kind: "line", both: false };
    };
    if (first.kind === "arrow") push("noHead", "ds.noHead", head(false, false));
    if (first.kind === "line" || first.both) push("oneHead", "ds.oneHead", head(false, true));
    if (!(first.kind === "arrow" && first.both)) push("twoHeads", "ds.twoHeads", head(true, true));
    push("thin", "ds.thin", (l) => (stroked(l) ? ({ ...l, width: Math.max(0.5, l.width * 0.5) } as Layer) : l));
    push("thick", "ds.thick", (l) => (stroked(l) ? ({ ...l, width: Math.min(500, l.width * 2) } as Layer) : l));
    push("dash", first.dash ? "ds.solidLine" : "ds.dashed", (l) => (l.kind === "line" || l.kind === "arrow" ? { ...l, dash: !first.dash } : l));
    if (first.kind === "arrow") push("bigHead", "ds.bigHead", (l) => (l.kind === "arrow" ? { ...l, head: Math.min(1000, l.head * 1.6) } : l));
  } else if (first.kind === "path" || first.kind === "rect" || first.kind === "ellipse") {
    // 명암이 있는 입체 그림은 밝고 어두운 차이를 지키며 색만 바꾼다(검정은 명암이 사라져서 빼고)
    const shaded = isShaded(selected);
    if (shaded) {
      const own = new Set(selected.flatMap((l) => [("fill" in l && l.fill) || "", "color" in l ? l.color : ""]).map((c) => c.toLowerCase()));
      candidateColors(baseColor(selected), [...METALS, ...SAFE.slice(1)].filter((c) => !own.has(c)), seed, 6).filter((c) => c !== "#000000")
        .forEach((c) => push(`color${c}`, "ds.color", reshade(selected, c), { color: c }));
    } else colors.forEach((c) => push(`color${c}`, "ds.color", (l) => recolor(l, c), { color: c }));
    const filled = first.fill !== null;
    if (filled) push("outline", "ds.outline", (l) => (l.kind === "path" || l.kind === "rect" || l.kind === "ellipse" ? { ...l, fill: null, width: Math.max(l.width, 2) } : l));
    if (!shaded && (!filled || !same(first.fill, first.color))) push("solid", "ds.solid", (l) => (l.kind === "path" || l.kind === "rect" || l.kind === "ellipse" ? { ...l, fill: l.color } : l));
    if (!filled || same(first.fill, first.color)) push("light", "ds.light", (l) => (l.kind === "path" || l.kind === "rect" || l.kind === "ellipse" ? { ...l, fill: lighten(l.color, 0.7), width: Math.max(l.width, 2) } : l));
    if (first.width > 0) {
      push("thin", "ds.thin", (l) => (stroked(l) ? ({ ...l, width: Math.max(0.5, l.width * 0.5) } as Layer) : l));
      push("thick", "ds.thick", (l) => (stroked(l) ? ({ ...l, width: Math.min(500, l.width * 2) } as Layer) : l));
    }
    if (first.kind === "path") push("dash", first.dash ? "ds.solidLine" : "ds.dashed", (l) => (l.kind === "path" ? { ...l, dash: !first.dash } : l));
    if (!shaded && closedShapes(selected)) {
      for (const shape of ["ellipse", "rect", "rounded", "triangle", "diamond", "hexagon", "star"] as const) {
        if ((shape === "ellipse" && first.kind === "ellipse") || (shape === "rect" && first.kind === "rect")) continue;
        push(`shape${shape}`, shape === "ellipse" || shape === "rect" ? `ds.shape.${shape}` : `ie.shape.${shape}`, (l) => swapShape(l, shape));
      }
    }
    push("gray", "ds.gray", (l) => (l.kind === "path" || l.kind === "rect" || l.kind === "ellipse" ? { ...l, color: gray(l.color), fill: l.fill && gray(l.fill) } : l));
  } else if (first.kind === "scale_bar") {
    for (const c of ["#ffffff", "#000000"].filter((c) => !same(c, first.color))) push(`color${c}`, "ds.color", (l) => recolor(l, c), { color: c });
    push("thick", "ds.thick", (l) => (l.kind === "scale_bar" ? { ...l, thickness: Math.min(1000, l.thickness * 1.8) } : l));
    push("thin", "ds.thin", (l) => (l.kind === "scale_bar" ? { ...l, thickness: Math.max(1, l.thickness * 0.6) } : l));
    push("label", first.show_label ? "ds.noLabel" : "ds.label", (l) => (l.kind === "scale_bar" ? { ...l, show_label: !first.show_label } : l));
    push("bigLabel", "ds.bigger", (l) => (l.kind === "scale_bar" ? { ...l, label_size: Math.min(2000, l.label_size * 1.3) } : l));
  } else if (first.kind === "inset") {
    for (const c of ["#ffffff", "#000000", ...SAFE.slice(1, 3)].filter((c) => !same(c, first.color))) push(`color${c}`, "ds.color", (l) => recolor(l, c), { color: c });
    push("thick", "ds.thick", (l) => (l.kind === "inset" ? { ...l, width: Math.min(500, Math.max(2, l.width * 2)) } : l));
    push("noBorder", "ds.noBorder", (l) => (l.kind === "inset" ? { ...l, width: 0 } : l));
    push("source", first.show_source ? "ds.noSource" : "ds.source", (l) => (l.kind === "inset" ? { ...l, show_source: !first.show_source } : l));
  }
  else if (first.kind === "image") {
    // 픽셀이라 색을 하나씩 바꿀 수는 없고, 비치는 정도와 방향만
    for (const o of [1, 0.6, 0.3]) push(`fade${o}`, "ds.fade", (l) => ({ ...l, opacity: o }), { percent: Math.round(o * 100) });
    const turn = (sx: number, sy: number) => (l: Layer): Layer => {
      const b = layerBox(l, null);
      return transformLayer(l, { kind: "scale", ox: b.x + b.w / 2, oy: b.y + b.h / 2, sx, sy });
    };
    push("flipH", "ie.flipH", turn(-1, 1));
    push("flipV", "ie.flipV", turn(1, -1));
  }
  // 바뀌는 것이 없는 예시는 뺀다(예: 이미 그 글꼴)
  return out.filter((v) => selected.some((l) => JSON.stringify(v.apply(l)) !== JSON.stringify(l)));
}

/** 예시를 고른 요소들에만 적용(같은 id 그대로, 순서 · 다른 요소는 그대로). */
export function applyVariant(layers: Layer[], ids: string[], variant: Variant): Layer[] {
  return layers.map((l) => (ids.includes(l.id) && !l.locked ? variant.apply(l) : l));
}
