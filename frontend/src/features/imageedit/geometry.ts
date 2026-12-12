/** 레이어 위치 계산: 자르기 · 회전 · 뒤집기 · 여백 때 레이어를 같이 옮기기, 고르기, 정렬, 축척 막대 길이. */
import { hitPath, mapPath, pathBox } from "./pathData";
import { textSize } from "./textSize";
import type { Calibration, EditOp, InsetLayer, Layer } from "./types";

type Pt = { x: number; y: number };
export type Box = { x: number; y: number; w: number; h: number };

/** 그림이 W × H 일 때 op 를 적용하면 점이 어디로 가는지. */
export function movePoint(p: Pt, op: EditOp, W: number, H: number): Pt {
  if (op.kind === "crop") return { x: p.x - Math.max(0, Math.floor(op.x + 0.5)), y: p.y - Math.max(0, Math.floor(op.y + 0.5)) };
  if (op.kind === "pad") return { x: p.x + op.left, y: p.y + op.top };
  if (op.kind === "flip") return op.axis === "h" ? { x: W - p.x, y: p.y } : { x: p.x, y: H - p.y };
  if (op.kind === "rotate") {
    if (op.turns === 1) return { x: H - p.y, y: p.x };
    if (op.turns === 2) return { x: W - p.x, y: H - p.y };
    return { x: p.y, y: W - p.x };
  }
  return p;
}

function moveBox(b: Box, op: EditOp, W: number, H: number): Box {
  const a = movePoint({ x: b.x, y: b.y }, op, W, H);
  const c = movePoint({ x: b.x + b.w, y: b.y + b.h }, op, W, H);
  return { x: Math.min(a.x, c.x), y: Math.min(a.y, c.y), w: Math.abs(c.x - a.x), h: Math.abs(c.y - a.y) };
}

/** 확대 삽입이 차지하는 자리(원래 네모의 가로세로 비율). */
export function insetBox(l: InsetLayer): Box {
  return { x: l.x, y: l.y, w: l.w, h: (l.w * l.sh) / l.sw };
}

/** 그림을 자르거나 돌릴 때 레이어도 같이. 글자 · 축척 막대는 기준점만 옮기고(글자는 눕히지 않음), 상자는 네 귀퉁이로 다시 잡는다. */
export function moveLayer(layer: Layer, op: EditOp, W: number, H: number): Layer {
  if (op.kind !== "crop" && op.kind !== "flip" && op.kind !== "rotate" && op.kind !== "pad") return layer;
  const m = (x: number, y: number) => movePoint({ x, y }, op, W, H);
  if (layer.kind === "line" || layer.kind === "arrow") {
    const a = m(layer.x1, layer.y1);
    const b = m(layer.x2, layer.y2);
    return { ...layer, x1: a.x, y1: a.y, x2: b.x, y2: b.y };
  }
  if (layer.kind === "rect" || layer.kind === "ellipse") return { ...layer, ...moveBox(layer, op, W, H) };
  if (layer.kind === "path") return { ...layer, d: mapPath(layer.d, m) };
  if (layer.kind === "inset") {
    const src = moveBox({ x: layer.sx, y: layer.sy, w: layer.sw, h: layer.sh }, op, W, H);
    const dst = moveBox(insetBox(layer), op, W, H);
    return { ...layer, sx: src.x, sy: src.y, sw: src.w, sh: src.h, x: dst.x, y: dst.y, w: dst.w };
  }
  if (layer.kind === "image") {
    // 가운데를 옮기고, 그림이 뒤집히면 조각도 뒤집고(각도는 반대로), 돌면 각도를 더한다
    const c = m(layer.x + layer.w / 2, layer.y + layer.h / 2);
    const next = { ...layer, x: c.x - layer.w / 2, y: c.y - layer.h / 2 };
    if (op.kind === "flip") return { ...next, rotation: -layer.rotation, ...(op.axis === "h" ? { flip_h: !layer.flip_h } : { flip_v: !layer.flip_v }) };
    return op.kind === "rotate" ? { ...next, rotation: turnBy(layer.rotation, op.turns * 90) } : next;
  }
  const p = m(layer.x, layer.y);
  return { ...layer, x: p.x, y: p.y };
}

/** 각도 더하기(-180 ~ 180). */
export function turnBy(from: number, deg: number): number {
  const r = (((from + deg) % 360) + 540) % 360 - 180;
  return Math.abs(r) < 1e-9 ? 0 : Math.round(r * 100) / 100;
}

/** 요소를 감싸는 상자(고르기 · 선택 표시 · 정렬 · 연결용). */
export function layerBox(layer: Layer, cal: Calibration | null): Box {
  if (layer.kind === "text") {
    const b = { x: layer.x, y: layer.y, ...textSize(layer) };
    return layer.rotation ? rotatedBox(b, layer.x, layer.y, layer.rotation) : b;
  }
  if (layer.kind === "path") {
    const b = pathBox(layer.d);
    const pad = layer.width / 2;
    return { x: b.x - pad, y: b.y - pad, w: b.w + pad * 2, h: b.h + pad * 2 };
  }
  if (layer.kind === "line" || layer.kind === "arrow") {
    const pad = Math.max(layer.width, layer.head / 2, 6);
    return { x: Math.min(layer.x1, layer.x2) - pad, y: Math.min(layer.y1, layer.y2) - pad, w: Math.abs(layer.x2 - layer.x1) + pad * 2, h: Math.abs(layer.y2 - layer.y1) + pad * 2 };
  }
  if (layer.kind === "scale_bar") {
    const len = cal ? layer.length / cal.pixel_size : 0;
    const top = layer.y - layer.thickness - (layer.show_label ? layer.label_size * 1.3 : 0);
    return { x: layer.x, y: top, w: Math.max(len, 10), h: layer.y - top };
  }
  if (layer.kind === "inset") return insetBox(layer);
  if (layer.kind === "image" && layer.rotation) return rotatedBox(layer, layer.x + layer.w / 2, layer.y + layer.h / 2, layer.rotation);
  return { x: layer.x, y: layer.y, w: layer.w, h: layer.h };
}

/** 상자를 (cx, cy) 중심으로 deg 만큼 돌렸을 때 감싸는 상자. */
export function rotatedBox(b: Box, cx: number, cy: number, deg: number): Box {
  const a = (deg * Math.PI) / 180, cos = Math.cos(a), sin = Math.sin(a);
  const pts = [[b.x, b.y], [b.x + b.w, b.y], [b.x, b.y + b.h], [b.x + b.w, b.y + b.h]].map(([x, y]) => ({
    x: cx + (x - cx) * cos - (y - cy) * sin, y: cy + (x - cx) * sin + (y - cy) * cos,
  }));
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  return { x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) };
}

function nearLine(p: Pt, a: Pt, b: Pt, tolerance: number): boolean {
  const dx = b.x - a.x, dy = b.y - a.y;
  const len2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2));
  return Math.hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy)) <= tolerance;
}

/** 누른 곳의 맨 위 레이어(숨긴 것 · 잠근 것은 건너뜀). tolerance 는 화면 몇 픽셀을 그림 픽셀로 바꾼 값. */
export function hitLayer(layers: Layer[], p: Pt, cal: Calibration | null, tolerance: number): Layer | null {
  for (let i = layers.length - 1; i >= 0; i--) {
    const layer = layers[i];
    if (!layer.visible || layer.locked) continue;
    if (layer.kind === "line" || layer.kind === "arrow") {
      if (nearLine(p, { x: layer.x1, y: layer.y1 }, { x: layer.x2, y: layer.y2 }, tolerance + layer.width / 2)) return layer;
      continue;
    }
    if (layer.kind === "path") {
      // 상자로 먼저 거르고(빠름), 그 안에서 실제 선 · 칠한 면을 본다
      const b = layerBox(layer, cal);
      if (p.x < b.x - tolerance || p.x > b.x + b.w + tolerance || p.y < b.y - tolerance || p.y > b.y + b.h + tolerance) continue;
      if (hitPath(layer.d, layer.fill !== null, p, tolerance + layer.width / 2)) return layer;
      continue;
    }
    const b = layerBox(layer, cal);
    if (p.x >= b.x - tolerance && p.x <= b.x + b.w + tolerance && p.y >= b.y - tolerance && p.y <= b.y + b.h + tolerance) return layer;
  }
  return null;
}

export function shiftLayer(layer: Layer, dx: number, dy: number): Layer {
  if (layer.kind === "line" || layer.kind === "arrow") return { ...layer, x1: layer.x1 + dx, y1: layer.y1 + dy, x2: layer.x2 + dx, y2: layer.y2 + dy };
  if (layer.kind === "path") return { ...layer, d: mapPath(layer.d, (x, y) => ({ x: x + dx, y: y + dy })) };
  return { ...layer, x: layer.x + dx, y: layer.y + dy };
}

export type Align = "left" | "hcenter" | "right" | "top" | "vcenter" | "bottom";

/**
 * 정렬: 여러 개면 고른 것들을 감싸는 상자에, 하나면 그림 전체(W × H)에 맞춘다(포토샵 · Figma 와 같은 규칙).
 * 축척 막대 · 글자는 상자 기준으로 옮긴다.
 */
export function alignLayers(layers: Layer[], ids: string[], how: Align, W: number, H: number, cal: Calibration | null): Layer[] {
  const chosen = layers.filter((l) => ids.includes(l.id));
  if (!chosen.length) return layers;
  const boxes = Object.fromEntries(chosen.map((l) => [l.id, layerBox(l, cal)]));
  const all = Object.values(boxes);
  const frame = chosen.length > 1
    ? { x: Math.min(...all.map((b) => b.x)), y: Math.min(...all.map((b) => b.y)), r: Math.max(...all.map((b) => b.x + b.w)), b: Math.max(...all.map((b) => b.y + b.h)) }
    : { x: 0, y: 0, r: W, b: H };
  return layers.map((l) => {
    const b = boxes[l.id];
    if (!b) return l;
    const dx = how === "left" ? frame.x - b.x : how === "right" ? frame.r - (b.x + b.w) : how === "hcenter" ? (frame.x + frame.r) / 2 - (b.x + b.w / 2) : 0;
    const dy = how === "top" ? frame.y - b.y : how === "bottom" ? frame.b - (b.y + b.h) : how === "vcenter" ? (frame.y + frame.b) / 2 - (b.y + b.h / 2) : 0;
    return shiftLayer(l, dx, dy);
  });
}

/** 그림 폭의 약 1/5 에 가까운 보기 좋은 길이(1 · 2 · 5 × 10ⁿ). */
export function niceLength(imageWidth: number, cal: Calibration): number {
  const target = (imageWidth / 5) * cal.pixel_size;
  const p = Math.pow(10, Math.floor(Math.log10(target)));
  const m = target / p;
  return (m >= 5 ? 5 : m >= 2 ? 2 : 1) * p;
}

let counter = 0;
export const newId = (prefix: string) => `${prefix}_${Date.now().toString(36)}${(counter++).toString(36)}`;

/** 다음 패널 글자(a → b → c …). 이미 있는 한 글자 굵은 글자를 보고 정한다. */
export function nextPanelLetter(layers: Layer[]): string {
  const used = new Set(layers.filter((l) => l.kind === "text" && l.bold && /^[a-z]$/i.test(l.text)).map((l) => (l as { text: string }).text.toLowerCase()));
  for (const c of "abcdefghijklmnopqrstuvwxyz") if (!used.has(c)) return c;
  return "a";
}

/** 고른 것들을 감싸는 상자. */
export function unionBox(boxes: Box[]): Box | null {
  if (!boxes.length) return null;
  const x = Math.min(...boxes.map((b) => b.x)), y = Math.min(...boxes.map((b) => b.y));
  return { x, y, w: Math.max(...boxes.map((b) => b.x + b.w)) - x, h: Math.max(...boxes.map((b) => b.y + b.h)) - y };
}

/**
 * 맞춤선(스마트 가이드): 옮기는 상자의 왼쪽 · 가운데 · 오른쪽(위 · 가운데 · 아래)이 기준선(그림 끝 · 가운데, 다른 레이어의 끝 · 가운데)에
 * tol 안으로 가까우면 붙인다. 붙은 선 자리를 돌려줘 화면에 그린다.
 */
export function snapDelta(box: Box, dx: number, dy: number, xs: number[], ys: number[], tol: number) {
  const pick = (start: number, size: number, d: number, lines: number[]) => {
    let best: { shift: number; at: number } | null = null;
    for (const edge of [start, start + size / 2, start + size]) {
      for (const line of lines) {
        const shift = line - (edge + d);
        if (Math.abs(shift) <= tol && (!best || Math.abs(shift) < Math.abs(best.shift))) best = { shift, at: line };
      }
    }
    return best;
  };
  const sx = pick(box.x, box.w, dx, xs);
  const sy = pick(box.y, box.h, dy, ys);
  return { dx: dx + (sx?.shift ?? 0), dy: dy + (sy?.shift ?? 0), vx: sx?.at ?? null, hy: sy?.at ?? null };
}

/** 기준선 후보: 그림 끝 · 가운데 + 다른 레이어 상자의 끝 · 가운데. */
export function snapLines(others: Box[], W: number, H: number) {
  return {
    xs: [0, W / 2, W, ...others.flatMap((b) => [b.x, b.x + b.w / 2, b.x + b.w])],
    ys: [0, H / 2, H, ...others.flatMap((b) => [b.y, b.y + b.h / 2, b.y + b.h])],
  };
}

/** Shift 고정: 선은 45° 단위, 상자는 정사각형, 옮기기는 가로나 세로 한쪽으로만. */
export function constrain(start: Pt, end: Pt, how: "angle" | "square" | "axis"): Pt {
  const dx = end.x - start.x, dy = end.y - start.y;
  if (how === "axis") return Math.abs(dx) >= Math.abs(dy) ? { x: end.x, y: start.y } : { x: start.x, y: end.y };
  if (how === "square") {
    const s = Math.max(Math.abs(dx), Math.abs(dy));
    return { x: start.x + Math.sign(dx || 1) * s, y: start.y + Math.sign(dy || 1) * s };
  }
  const len = Math.hypot(dx, dy);
  const angle = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * (Math.PI / 4);
  return { x: start.x + Math.round(Math.cos(angle) * len * 1e6) / 1e6, y: start.y + Math.round(Math.sin(angle) * len * 1e6) / 1e6 };
}
