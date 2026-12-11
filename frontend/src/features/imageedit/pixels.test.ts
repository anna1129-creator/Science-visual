import { describe, expect, it } from "vitest";
import { applyAll, applyOp, OpOutside, sizeAfter, toneLut, type Pixels } from "./pixels";
import { hitLayer, moveLayer, movePoint, nextPanelLetter, niceLength } from "./geometry";
import type { Layer } from "./types";

// 서버 테스트(backend/tests/test_imageedit.py LUT_CASES)와 같은 값이어야 한다.
const LUT_CASES: [[number, number, number], Record<number, number>][] = [
  [[0, 0, 1], { 0: 0, 64: 64, 128: 128, 200: 200, 255: 255 }],
  [[20, 30, 1.5], { 0: 0, 64: 108, 128: 182, 200: 250, 255: 255 }],
  [[-40, -50, 0.7], { 0: 4, 64: 21, 128: 46, 200: 79, 255: 109 }],
];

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
    const out = applyAll(img, [], { brightness: 0, contrast: 0, gamma: 1, grayscale: true });
    expect([0, 1, 2, 3].map((x) => px(out, x, 0)[0])).toEqual([76, 150, 29, 18]);
    expect([0, 1, 2, 3].map((x) => px(out, x, 0)[3])).toEqual([10, 20, 30, 40]);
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
    const rect: Layer = { id: "r", name: "", visible: true, opacity: 1, kind: "rect", x: 1, y: 1, w: 2, h: 1, color: "#000000", width: 1, fill: null };
    expect(moveLayer(rect, { kind: "rotate", turns: 1 }, 6, 4)).toMatchObject({ x: 2, y: 1, w: 1, h: 2 });
  });

  it("hit test picks the top visible layer and lines by distance", () => {
    const base = { name: "", visible: true, opacity: 1 };
    const layers: Layer[] = [
      { ...base, id: "box", kind: "rect", x: 0, y: 0, w: 100, h: 100, color: "#000000", width: 1, fill: null },
      { ...base, id: "line", kind: "line", x1: 0, y1: 50, x2: 100, y2: 50, color: "#000000", width: 2, head: 0 },
      { ...base, id: "hidden", kind: "rect", x: 0, y: 0, w: 100, h: 100, color: "#000000", width: 1, fill: null, visible: false },
    ];
    expect(hitLayer(layers, { x: 50, y: 52 }, null, 3)?.id).toBe("line");
    expect(hitLayer(layers, { x: 50, y: 80 }, null, 3)?.id).toBe("box");
    expect(hitLayer(layers, { x: 300, y: 300 }, null, 3)).toBeNull();
  });

  it("scale bar length and panel letters", () => {
    expect(niceLength(1000, { pixel_size: 0.01, unit: "µm" })).toBe(2);
    expect(niceLength(1000, { pixel_size: 1, unit: "nm" })).toBe(200);
    const a: Layer = { id: "a", name: "", visible: true, opacity: 1, kind: "text", x: 0, y: 0, text: "a", size: 40, color: "#000000", bold: true };
    expect(nextPanelLetter([])).toBe("a");
    expect(nextPanelLetter([a])).toBe("b");
  });
});
