/**
 * 픽셀 계산(8비트 RGBA). 서버 backend/app/imageedit/pixels.py 와 같은 식 — 바꾸면 두 곳을 함께.
 *   k  = (100 + contrast) / 100
 *   v1 = clip((v - 0.5) * k + 0.5 + brightness / 200, 0, 1)
 *   출력 = floor(v1 ** (1 / gamma) * 255 + 0.5)
 * 흑백: floor(0.299 R + 0.587 G + 0.114 B + 0.5). 알파는 그대로.
 */
import type { Adjust, EditOp } from "./types";

export interface Pixels {
  width: number;
  height: number;
  data: Uint8ClampedArray;
}

export class OpOutside extends Error {
  constructor(public index: number, public kind: string) {
    super(`op ${index} (${kind}) is outside the image`);
  }
}

export function toneLut(brightness = 0, contrast = 0, gamma = 1): Uint8Array {
  const lut = new Uint8Array(256);
  const k = (100 + contrast) / 100;
  for (let i = 0; i < 256; i++) {
    let v = (i / 255 - 0.5) * k + 0.5 + brightness / 200;
    v = Math.min(1, Math.max(0, v));
    lut[i] = Math.floor(Math.pow(v, 1 / gamma) * 255 + 0.5);
  }
  return lut;
}

const blank = (width: number, height: number): Pixels => ({ width, height, data: new Uint8ClampedArray(width * height * 4) });
const round = (v: number) => Math.floor(v + 0.5);

/** (x0, y0, x1, y1) 를 그림 안으로(정수, 반올림). 넓이가 0 이면 null. */
export function clipBox(op: { x: number; y: number; w: number; h: number }, width: number, height: number) {
  const x0 = Math.max(0, round(op.x));
  const y0 = Math.max(0, round(op.y));
  const x1 = Math.min(width, round(op.x + op.w));
  const y1 = Math.min(height, round(op.y + op.h));
  return x1 <= x0 || y1 <= y0 ? null : { x0, y0, x1, y1 };
}

function hex(color: string): [number, number, number] {
  return [parseInt(color.slice(1, 3), 16), parseInt(color.slice(3, 5), 16), parseInt(color.slice(5, 7), 16)];
}

export function applyOp(src: Pixels, op: EditOp, index = 0): Pixels {
  const { width: W, height: H, data } = src;
  if (op.kind === "rotate") {
    const turns = op.turns;
    const out = turns === 2 ? blank(W, H) : blank(H, W);
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        // 시계 방향 90° × turns
        let nx: number, ny: number;
        if (turns === 1) { nx = H - 1 - y; ny = x; }
        else if (turns === 2) { nx = W - 1 - x; ny = H - 1 - y; }
        else { nx = y; ny = W - 1 - x; }
        const s = (y * W + x) * 4;
        const d = (ny * out.width + nx) * 4;
        out.data[d] = data[s]; out.data[d + 1] = data[s + 1]; out.data[d + 2] = data[s + 2]; out.data[d + 3] = data[s + 3];
      }
    }
    return out;
  }
  if (op.kind === "flip") {
    const out = blank(W, H);
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const sx = op.axis === "h" ? W - 1 - x : x;
        const sy = op.axis === "v" ? H - 1 - y : y;
        const s = (sy * W + sx) * 4;
        const d = (y * W + x) * 4;
        out.data[d] = data[s]; out.data[d + 1] = data[s + 1]; out.data[d + 2] = data[s + 2]; out.data[d + 3] = data[s + 3];
      }
    }
    return out;
  }
  const box = clipBox(op, W, H);
  if (!box) throw new OpOutside(index, op.kind);
  const { x0, y0, x1, y1 } = box;
  if (op.kind === "crop") {
    const out = blank(x1 - x0, y1 - y0);
    for (let y = y0; y < y1; y++) out.data.set(data.subarray((y * W + x0) * 4, (y * W + x1) * 4), (y - y0) * out.width * 4);
    return out;
  }
  const out: Pixels = { width: W, height: H, data: new Uint8ClampedArray(data) };
  if (op.kind === "region_adjust") {
    const lut = toneLut(op.brightness, op.contrast, 1);
    for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
      const i = (y * W + x) * 4;
      out.data[i] = lut[data[i]]; out.data[i + 1] = lut[data[i + 1]]; out.data[i + 2] = lut[data[i + 2]];
    }
  } else if (op.kind === "erase") {
    const [r, g, b] = hex(op.color);
    for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
      const i = (y * W + x) * 4;
      out.data[i] = r; out.data[i + 1] = g; out.data[i + 2] = b; out.data[i + 3] = 255;
    }
  } else if (op.kind === "clone") {
    const tx = round(op.dx);
    const ty = round(op.dy);
    const sx0 = Math.max(0, -tx), sy0 = Math.max(0, -ty);
    const dx0 = Math.max(0, tx), dy0 = Math.max(0, ty);
    const w = Math.min(x1 - x0 - sx0, W - dx0);
    const h = Math.min(y1 - y0 - sy0, H - dy0);
    if (w <= 0 || h <= 0) throw new OpOutside(index, op.kind);
    for (let y = 0; y < h; y++) {
      const s = ((y0 + sy0 + y) * W + x0 + sx0) * 4;
      out.data.set(data.subarray(s, s + w * 4), ((dy0 + y) * W + dx0) * 4);
    }
  }
  return out;
}

/** 편집 목록만(전체 보정 전). 화면은 이것을 기억해 두고 보정 슬라이더는 toneOnly 로 빠르게. */
export function applyOps(src: Pixels, ops: EditOp[]): Pixels {
  return ops.reduce((img, op, i) => applyOp(img, op, i), src);
}

export function applyAdjust(src: Pixels, adjust: Adjust): Pixels {
  const neutral = !adjust.brightness && !adjust.contrast && adjust.gamma === 1;
  if (neutral && !adjust.grayscale) return src;
  const out: Pixels = { width: src.width, height: src.height, data: new Uint8ClampedArray(src.data) };
  const d = out.data;
  if (!neutral) {
    const lut = toneLut(adjust.brightness, adjust.contrast, adjust.gamma);
    for (let i = 0; i < d.length; i += 4) { d[i] = lut[d[i]]; d[i + 1] = lut[d[i + 1]]; d[i + 2] = lut[d[i + 2]]; }
  }
  if (adjust.grayscale) {
    for (let i = 0; i < d.length; i += 4) {
      const y = Math.floor(0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2] + 0.5);
      d[i] = d[i + 1] = d[i + 2] = y;
    }
  }
  return out;
}

export const applyAll = (src: Pixels, ops: EditOp[], adjust: Adjust) => applyAdjust(applyOps(src, ops), adjust);

/** 편집 목록을 거친 뒤의 그림 크기(픽셀을 계산하지 않고). */
export function sizeAfter(width: number, height: number, ops: EditOp[]): { width: number; height: number } {
  let w = width, h = height;
  for (const op of ops) {
    if (op.kind === "rotate" && op.turns !== 2) [w, h] = [h, w];
    if (op.kind === "crop") {
      const b = clipBox(op, w, h);
      if (b) { w = b.x1 - b.x0; h = b.y1 - b.y0; }
    }
  }
  return { width: w, height: h };
}
