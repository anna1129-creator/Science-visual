/** 고른 레이어 크기 바꾸기 · 돌리기 · 뒤집기(Illustrator 처럼 상자 손잡이로). 선 굵기는 그대로 둔다. */
import { insetBox, turnBy } from "./geometry";
import { ellipseD, mapPath, rectD } from "./pathData";
import type { Layer, PathLayer } from "./types";

type Pt = { x: number; y: number };

export type Change =
  | { kind: "scale"; ox: number; oy: number; sx: number; sy: number }
  | { kind: "rotate"; cx: number; cy: number; deg: number };

export function applyChange(c: Change, x: number, y: number): Pt {
  if (c.kind === "scale") return { x: c.ox + (x - c.ox) * c.sx, y: c.oy + (y - c.oy) * c.sy };
  const a = (c.deg * Math.PI) / 180, cos = Math.cos(a), sin = Math.sin(a);
  const dx = x - c.cx, dy = y - c.cy;
  return { x: c.cx + dx * cos - dy * sin, y: c.cy + dx * sin + dy * cos };
}

/** 네모 · 동그라미 → 같은 모양의 패스(돌리거나 점을 고치려면). 선 · 화살표는 끝점이 있어 바꾸지 않는다. */
export function toPath(layer: Layer): PathLayer | null {
  const base = { id: layer.id, name: layer.name, visible: layer.visible, locked: layer.locked, opacity: layer.opacity, group: layer.group, scene: layer.scene, adjust: layer.adjust };
  if (layer.kind === "rect" || layer.kind === "ellipse") {
    return { ...base, kind: "path", d: layer.kind === "rect" ? rectD(layer) : ellipseD(layer), color: layer.color, width: layer.width, fill: layer.fill, dash: false };
  }
  if (layer.kind === "line") {
    return { ...base, kind: "path", d: `M${layer.x1} ${layer.y1} L${layer.x2} ${layer.y2}`, color: layer.color, width: layer.width, fill: null, dash: layer.dash };
  }
  return null;
}

export function transformLayer(layer: Layer, c: Change): Layer {
  const f = (x: number, y: number) => applyChange(c, x, y);
  if (layer.kind === "path") return { ...layer, d: mapPath(layer.d, f) };
  if (layer.kind === "line" || layer.kind === "arrow") {
    const a = f(layer.x1, layer.y1), b = f(layer.x2, layer.y2);
    return { ...layer, x1: a.x, y1: a.y, x2: b.x, y2: b.y };
  }
  if (layer.kind === "rect" || layer.kind === "ellipse") {
    if (c.kind === "rotate") return transformLayer(toPath(layer)!, c);
    const a = f(layer.x, layer.y), b = f(layer.x + layer.w, layer.y + layer.h);
    return { ...layer, x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.max(1, Math.abs(b.x - a.x)), h: Math.max(1, Math.abs(b.y - a.y)) };
  }
  if (layer.kind === "text") {
    const p = f(layer.x, layer.y);
    if (c.kind === "rotate") return { ...layer, x: p.x, y: p.y, rotation: turnBy(layer.rotation ?? 0, c.deg) };
    const k = Math.sqrt(Math.abs(c.sx * c.sy));
    return { ...layer, x: p.x, y: p.y, size: Math.max(4, Math.min(2000, layer.size * k)) };
  }
  if (layer.kind === "inset") {
    const b = insetBox(layer);
    if (c.kind === "rotate") {
      const m = f(b.x + b.w / 2, b.y + b.h / 2);
      return { ...layer, x: m.x - b.w / 2, y: m.y - b.h / 2 };
    }
    const a = f(b.x, b.y), e = f(b.x + b.w, b.y + b.h);
    return { ...layer, x: Math.min(a.x, e.x), y: Math.min(a.y, e.y), w: Math.max(4, Math.abs(e.x - a.x)) };
  }
  if (layer.kind === "image") {
    const m = f(layer.x + layer.w / 2, layer.y + layer.h / 2);
    if (c.kind === "rotate") return { ...layer, x: m.x - layer.w / 2, y: m.y - layer.h / 2, rotation: turnBy(layer.rotation, c.deg) };
    // 돌린 그림은 기울어지지 않게 가로세로 같은 비율로만 키운다
    const same = Math.sqrt(Math.abs(c.sx * c.sy));
    const w = Math.max(1, layer.w * (layer.rotation ? same : Math.abs(c.sx))), h = Math.max(1, layer.h * (layer.rotation ? same : Math.abs(c.sy)));
    return { ...layer, x: m.x - w / 2, y: m.y - h / 2, w, h, rotation: c.sx * c.sy < 0 ? -layer.rotation : layer.rotation,
      flip_h: c.sx < 0 ? !layer.flip_h : layer.flip_h, flip_v: c.sy < 0 ? !layer.flip_v : layer.flip_v };
  }
  const p = f(layer.x, layer.y);
  return { ...layer, x: p.x, y: p.y };
}

/** 상자 손잡이(8개) 이름 → 상자에서의 자리(0 · 0.5 · 1). */
export const HANDLES = { nw: [0, 0], n: [0.5, 0], ne: [1, 0], e: [1, 0.5], se: [1, 1], s: [0.5, 1], sw: [0, 1], w: [0, 0.5] } as const;
export type HandleName = keyof typeof HANDLES;

/**
 * 손잡이를 p 로 끌 때의 크기 바꾸기. 반대쪽이 고정점(Alt 면 가운데). Shift 면 가로세로 같은 비율.
 * 상자가 0 이 되지 않게, 넘어가면 뒤집힌다(음수 배율).
 */
export function scaleFromHandle(box: { x: number; y: number; w: number; h: number }, handle: HandleName, p: Pt, uniform: boolean, fromCenter: boolean): Change {
  const [hx, hy] = HANDLES[handle];
  const ox = fromCenter ? box.x + box.w / 2 : box.x + box.w * (1 - hx);
  const oy = fromCenter ? box.y + box.h / 2 : box.y + box.h * (1 - hy);
  const gx = box.x + box.w * hx, gy = box.y + box.h * hy;
  const safe = (v: number) => (Math.abs(v) < 0.01 ? (v < 0 ? -0.01 : 0.01) : v);
  let sx = hx === 0.5 || gx === ox ? 1 : safe((p.x - ox) / (gx - ox));
  let sy = hy === 0.5 || gy === oy ? 1 : safe((p.y - oy) / (gy - oy));
  if (uniform) {
    const k = hx === 0.5 ? sy : hy === 0.5 ? sx : Math.max(Math.abs(sx), Math.abs(sy));
    sx = Math.sign(sx) * Math.abs(k);
    sy = Math.sign(sy) * Math.abs(k);
  }
  return { kind: "scale", ox, oy, sx, sy };
}
