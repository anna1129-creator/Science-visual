/** 레이어 위치 계산: 자르기 · 회전 · 뒤집기 때 레이어를 같이 옮기기, 고르기(누른 곳의 레이어), 축척 막대 길이. */
import type { Calibration, EditOp, Layer } from "./types";

type Pt = { x: number; y: number };

/** 그림이 W × H 일 때 op 를 적용하면 점이 어디로 가는지. */
export function movePoint(p: Pt, op: EditOp, W: number, H: number): Pt {
  if (op.kind === "crop") return { x: p.x - Math.max(0, Math.floor(op.x + 0.5)), y: p.y - Math.max(0, Math.floor(op.y + 0.5)) };
  if (op.kind === "flip") return op.axis === "h" ? { x: W - p.x, y: p.y } : { x: p.x, y: H - p.y };
  if (op.kind === "rotate") {
    if (op.turns === 1) return { x: H - p.y, y: p.x };
    if (op.turns === 2) return { x: W - p.x, y: H - p.y };
    return { x: p.y, y: W - p.x };
  }
  return p;
}

/** 그림을 자르거나 돌릴 때 레이어도 같이. 글자 · 축척 막대는 기준점만 옮기고(글자는 눕히지 않음), 상자는 네 귀퉁이로 다시 잡는다. */
export function moveLayer(layer: Layer, op: EditOp, W: number, H: number): Layer {
  if (op.kind !== "crop" && op.kind !== "flip" && op.kind !== "rotate") return layer;
  const m = (x: number, y: number) => movePoint({ x, y }, op, W, H);
  if (layer.kind === "line" || layer.kind === "arrow") {
    const a = m(layer.x1, layer.y1);
    const b = m(layer.x2, layer.y2);
    return { ...layer, x1: a.x, y1: a.y, x2: b.x, y2: b.y };
  }
  if (layer.kind === "rect" || layer.kind === "ellipse") {
    const a = m(layer.x, layer.y);
    const b = m(layer.x + layer.w, layer.y + layer.h);
    return { ...layer, x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y) };
  }
  const p = m(layer.x, layer.y);
  return { ...layer, x: p.x, y: p.y };
}

/** 대략의 상자(고르기 · 선택 표시용). 글자 폭은 글자 수 × 0.6 × 크기로 어림. */
export function layerBox(layer: Layer, cal: Calibration | null): { x: number; y: number; w: number; h: number } {
  if (layer.kind === "text") {
    const lines = layer.text.split("\n");
    const longest = Math.max(...lines.map((l) => l.length), 1);
    return { x: layer.x, y: layer.y, w: longest * layer.size * 0.6, h: lines.length * layer.size * 1.15 };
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
  return { x: layer.x, y: layer.y, w: layer.w, h: layer.h };
}

function nearLine(p: Pt, a: Pt, b: Pt, tolerance: number): boolean {
  const dx = b.x - a.x, dy = b.y - a.y;
  const len2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2));
  return Math.hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy)) <= tolerance;
}

/** 누른 곳의 맨 위 레이어(숨긴 것은 건너뜀). tolerance 는 화면 몇 픽셀을 그림 픽셀로 바꾼 값. */
export function hitLayer(layers: Layer[], p: Pt, cal: Calibration | null, tolerance: number): Layer | null {
  for (let i = layers.length - 1; i >= 0; i--) {
    const layer = layers[i];
    if (!layer.visible) continue;
    if (layer.kind === "line" || layer.kind === "arrow") {
      if (nearLine(p, { x: layer.x1, y: layer.y1 }, { x: layer.x2, y: layer.y2 }, tolerance + layer.width / 2)) return layer;
      continue;
    }
    const b = layerBox(layer, cal);
    if (p.x >= b.x - tolerance && p.x <= b.x + b.w + tolerance && p.y >= b.y - tolerance && p.y <= b.y + b.h + tolerance) return layer;
  }
  return null;
}

export function shiftLayer(layer: Layer, dx: number, dy: number): Layer {
  if (layer.kind === "line" || layer.kind === "arrow") return { ...layer, x1: layer.x1 + dx, y1: layer.y1 + dy, x2: layer.x2 + dx, y2: layer.y2 + dy };
  return { ...layer, x: layer.x + dx, y: layer.y + dy };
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
