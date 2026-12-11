import { describe, expect, it } from "vitest";
import { applyAll, applyOp, autoLevels, OpOutside, sizeAfter, toneLut, type Pixels } from "./pixels";
import { alignLayers, hitLayer, moveLayer, movePoint, nextPanelLetter, niceLength } from "./geometry";
import { NEUTRAL, type Adjust, type Layer } from "./types";

// 서버 테스트(backend/tests/test_imageedit.py LUT_CASES)와 같은 값이어야 한다.
const LUT_CASES: [[number, number, number], Record<number, number>][] = [
  [[0, 0, 1], { 0: 0, 64: 64, 128: 128, 200: 200, 255: 255 }],
  [[20, 30, 1.5], { 0: 0, 64: 108, 128: 182, 200: 250, 255: 255 }],
  [[-40, -50, 0.7], { 0: 4, 64: 21, 128: 46, 200: 79, 255: 109 }],
];
// 서버 LEVEL_CASES 와 같은 값(밝기, 대비, 감마, 검은 점, 흰 점).
const LEVEL_CASES: [[number, number, number, number, number], Record<number, number>][] = [
  [[0, 0, 1, 30, 200], { 0: 0, 30: 0, 64: 51, 128: 147, 200: 255, 255: 255 }],
  [[10, 20, 1.2, 16, 235], { 0: 0, 64: 70, 128: 158, 200: 246, 255: 255 }],
];
const adj = (patch: Partial<Adjust>): Adjust => ({ ...NEUTRAL, ...patch });
const LAYER = { name: "", visible: true, locked: false, opacity: 1 };

/** 픽셀마다 R = x, G = y (어디로 옮겨졌는지 보이게). */
function ramp(w = 6, h = 4): Pixels {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) data.set([x, y, 0, 255], (y * w + x) * 4);
  return { width: w, height: h, data };
}
const px = (p: Pixels, x: number, y: number) => [...p.data.subarray((y * p.width + x) * 4, (y * p.width + x) * 4 + 4)];

describe("tone (same as server)", () => {
  it.each(LUT_CASES)("lut %j", (params, expected) => {
    const lut = toneLut(...params);
    for (const [i, v] of Object.entries(expected)) expect(lut[Number(i)]).toBe(v);
  });

  it("grayscale formula, alpha kept", () => {
    const img: Pixels = { width: 4, height: 1, data: new Uint8ClampedArray([255, 0, 0, 10, 0, 255, 0, 20, 0, 0, 255, 30, 10, 20, 30, 40]) };
    const out = applyAll(img, [], adj({ grayscale: true }));
    expect([0, 1, 2, 3].map((x) => px(out, x, 0)[0])).toEqual([76, 150, 29, 18]);
    expect([0, 1, 2, 3].map((x) => px(out, x, 0)[3])).toEqual([10, 20, 30, 40]);
  });

  it.each(LEVEL_CASES)("levels %j", (params, expected) => {
    const lut = toneLut(...params);
    for (const [i, v] of Object.entries(expected)) expect(lut[Number(i)]).toBe(v);
  });

  it("saturation, invert, tint (same as server)", () => {
    const img: Pixels = { width: 2, height: 1, data: new Uint8ClampedArray([200, 100, 50, 255, 10, 220, 90, 7]) };
    const rgb = (p: Pixels) => [px(p, 0, 0).slice(0, 3), px(p, 1, 0).slice(0, 3)];
    expect(rgb(applyAll(img, [], adj({ saturation: 50 })))).toEqual([[238, 88, 13], [0, 255, 64]]);
    expect(rgb(applyAll(img, [], adj({ saturation: -100 })))).toEqual([[124, 124, 124], [142, 142, 142]]);
    expect(rgb(applyAll(img, [], adj({ tint: "magenta" })))).toEqual([[124, 0, 124], [142, 0, 142]]);
    const inv = applyAll(img, [], adj({ invert: true }));
    expect(px(inv, 0, 0).slice(0, 3)).toEqual([55, 155, 205]);
    expect(px(inv, 1, 0)[3]).toBe(7);
  });

  it("levels come before tint (same as server)", () => {
    const img: Pixels = { width: 1, height: 1, data: new Uint8ClampedArray([100, 100, 100, 255]) };
    expect(px(applyAll(img, [], adj({ black: 50, white: 150, tint: "green" })), 0, 0).slice(0, 3)).toEqual([0, 128, 0]);
  });

  it("auto levels skips the extreme 0.5 %", () => {
    // 1000 픽셀: 0 이 3개(0.3 %), 나머지는 40 ~ 219 고르게, 255 가 3개
    const data = new Uint8ClampedArray(1000 * 4);
    for (let i = 0; i < 1000; i++) {
      const v = i < 3 ? 0 : i >= 997 ? 255 : 40 + ((i - 3) % 180);
      data.set([v, v, v, 255], i * 4);
    }
    expect(autoLevels({ width: 1000, height: 1, data })).toEqual({ black: 40, white: 219 });
    const flat = new Uint8ClampedArray(400).fill(128);
    expect(autoLevels({ width: 100, height: 1, data: flat })).toEqual({ black: 0, white: 255 });
  });
});

describe("ops (same as server)", () => {
  it("rotates clockwise and flips", () => {
    const out = applyOp(ramp(), { kind: "rotate", turns: 1 });
    expect([out.width, out.height]).toEqual([4, 6]);
    expect(px(out, 0, 0).slice(0, 2)).toEqual([0, 3]);
    expect(px(out, 3, 0).slice(0, 2)).toEqual([0, 0]);
    const back = applyOp(applyOp(out, { kind: "rotate", turns: 2 }), { kind: "rotate", turns: 1 });
    expect([...back.data]).toEqual([...ramp().data]);
    expect(px(applyOp(ramp(), { kind: "flip", axis: "h" }), 0, 0)[0]).toBe(5);
    expect(px(applyOp(ramp(), { kind: "flip", axis: "v" }), 0, 0)[1]).toBe(3);
  });

  it("crop rounds and clips like the server", () => {
    const out = applyOp(ramp(), { kind: "crop", x: 1.4, y: -3, w: 100, h: 4.6 });
    expect([out.width, out.height]).toEqual([5, 2]);
    expect(px(out, 0, 0)[0]).toBe(1);
    expect(() => applyOp(ramp(), { kind: "crop", x: 50, y: 0, w: 3, h: 3 }, 2)).toThrow(OpOutside);
    expect(sizeAfter(6, 4, [{ kind: "crop", x: 1.4, y: -3, w: 100, h: 4.6 }, { kind: "rotate", turns: 3 }])).toEqual({ width: 2, height: 5 });
  });

  it("pad keeps pixels and fills the margin (same as server)", () => {
    const op = { kind: "pad", top: 1, right: 2, bottom: 0, left: 1, color: "#ff0000" } as const;
    const out = applyOp(ramp(3, 2), op);
    expect([out.width, out.height]).toEqual([6, 3]);
    expect(px(out, 0, 0).slice(0, 3)).toEqual([255, 0, 0]);
    expect(px(out, 1, 1)).toEqual(px(ramp(3, 2), 0, 0));
    expect(px(out, 3, 2)).toEqual(px(ramp(3, 2), 2, 1));
    expect(sizeAfter(3, 2, [op])).toEqual({ width: 6, height: 3 });
    expect(movePoint({ x: 0, y: 0 }, op, 3, 2)).toEqual({ x: 1, y: 1 });
  });

  it("partial ops touch only their box; clone is clipped", () => {
    const flat: Pixels = { width: 10, height: 10, data: new Uint8ClampedArray(400).map((_, i) => (i % 4 === 3 ? 255 : 100)) };
    const adj = applyOp(flat, { kind: "region_adjust", x: 2, y: 2, w: 3, h: 3, brightness: 50, contrast: 0 });
    expect(px(adj, 3, 3)[0]).toBe(toneLut(50, 0)[100]);
    expect(px(adj, 0, 0)[0]).toBe(100);
    const er = applyOp(flat, { kind: "erase", x: 0, y: 0, w: 2, h: 2, color: "#ff0000" });
    expect(px(er, 1, 1).slice(0, 3)).toEqual([255, 0, 0]);
    const cl = applyOp(ramp(10, 10), { kind: "clone", x: 0, y: 0, w: 3, h: 3, dx: 8, dy: 8 });
    expect(px(cl, 8, 8).slice(0, 2)).toEqual([0, 0]);
    expect(px(cl, 9, 9).slice(0, 2)).toEqual([1, 1]);
  });
});

describe("layers follow the image", () => {
  it("points move with rotate / flip / crop", () => {
    expect(movePoint({ x: 0, y: 4 }, { kind: "rotate", turns: 1 }, 6, 4)).toEqual({ x: 0, y: 0 });
    expect(movePoint({ x: 1, y: 1 }, { kind: "flip", axis: "h" }, 6, 4)).toEqual({ x: 5, y: 1 });
    expect(movePoint({ x: 10, y: 10 }, { kind: "crop", x: 3.6, y: 2, w: 5, h: 5 }, 20, 20)).toEqual({ x: 6, y: 8 });
  });

  it("a box stays a box after rotation", () => {
    const rect: Layer = { ...LAYER, id: "r", kind: "rect", x: 1, y: 1, w: 2, h: 1, color: "#000000", width: 1, fill: null };
    expect(moveLayer(rect, { kind: "rotate", turns: 1 }, 6, 4)).toMatchObject({ x: 2, y: 1, w: 1, h: 2 });
  });

  it("hit test picks the top visible layer and lines by distance", () => {
    const layers: Layer[] = [
      { ...LAYER, id: "box", kind: "rect", x: 0, y: 0, w: 100, h: 100, color: "#000000", width: 1, fill: null },
      { ...LAYER, id: "line", kind: "line", x1: 0, y1: 50, x2: 100, y2: 50, color: "#000000", width: 2, head: 0, dash: false, both: false },
      { ...LAYER, id: "hidden", kind: "rect", x: 0, y: 0, w: 100, h: 100, color: "#000000", width: 1, fill: null, visible: false },
    ];
    expect(hitLayer(layers, { x: 50, y: 52 }, null, 3)?.id).toBe("line");
    expect(hitLayer(layers, { x: 50, y: 80 }, null, 3)?.id).toBe("box");
    expect(hitLayer(layers, { x: 300, y: 300 }, null, 3)).toBeNull();
    const lockedTop = [...layers, { ...LAYER, id: "lock", kind: "rect", x: 0, y: 0, w: 100, h: 100, color: "#000000", width: 1, fill: null, locked: true } as Layer];
    expect(hitLayer(lockedTop, { x: 50, y: 80 }, null, 3)?.id).toBe("box");
  });

  it("align: several to their bounds, one to the image", () => {
    const box = (id: string, x: number, y: number, w: number, h: number): Layer => ({ ...LAYER, id, kind: "rect", x, y, w, h, color: "#000000", width: 1, fill: null });
    const layers = [box("a", 10, 10, 20, 20), box("b", 50, 40, 10, 10), box("c", 0, 0, 5, 5)];
    const left = alignLayers(layers, ["a", "b"], "left", 200, 100, null);
    expect(left.map((l) => ("x" in l ? l.x : null))).toEqual([10, 10, 0]);
    const bottom = alignLayers(layers, ["a", "b"], "bottom", 200, 100, null);
    expect(bottom.map((l) => ("y" in l ? l.y : null))).toEqual([30, 40, 0]);
    const center = alignLayers(layers, ["b"], "hcenter", 200, 100, null);
    expect(center[1]).toMatchObject({ x: 95, y: 40 });
  });

  it("scale bar length and panel letters", () => {
    expect(niceLength(1000, { pixel_size: 0.01, unit: "µm" })).toBe(2);
    expect(niceLength(1000, { pixel_size: 1, unit: "nm" })).toBe(200);
    const a: Layer = { ...LAYER, id: "a", kind: "text", x: 0, y: 0, text: "a", size: 40, color: "#000000", bold: true, italic: false, font: "sans", background: null };
    expect(nextPanelLetter([])).toBe("a");
    expect(nextPanelLetter([a])).toBe("b");
  });
});
