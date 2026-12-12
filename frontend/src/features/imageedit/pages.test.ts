import { describe, expect, it } from "vitest";
import { layerBox } from "./geometry";
import { pagesOf, scenePage } from "./pages";
import { adjustFilter, adjustLayers, applyAdjust, toneColor, toneLayer } from "./pixels";
import { takeApart, typeLine } from "./scenes";
import { emptySpec, NEUTRAL, type ImageDoc, type ImageEditSpec, type ImageLayer, type Layer, type TakenApart } from "./types";

const base = { name: "", visible: true, locked: false, opacity: 1 };
const rect = (id: string, x: number, scene: string | null = null): Layer => ({ ...base, id, kind: "rect", x, y: 100, w: 100, h: 50, color: "#204060", width: 2, fill: "#c86432", scene });
const photo: ImageLayer = { ...base, id: "ph", kind: "image", src: "a", role: "photo", x: 100, y: 0, w: 1000, h: 500, rotation: 0, flip_h: false, flip_v: false };
const got: TakenApart = {
  pieces: [
    { src: "b", kind: "object", scene: 0, x: 0.1, y: 0.2, w: 0.1, h: 0.2, tall: 0, bold: false, color: "#000000", caption: false },
    { src: "c", kind: "object", scene: 1, x: 0.7, y: 0.2, w: 0.1, h: 0.2, tall: 0, bold: false, color: "#000000", caption: false },
    { src: "d", kind: "text", scene: 1, x: 0.65, y: 0.5, w: 0.2, h: 0.06, tall: 0.04, bold: true, color: "#111111", caption: true }],
  arrows: [{ x1: 0.25, y1: 0.3, x2: 0.65, y2: 0.3, width: 0.01, head: 0.04, both: false, color: "#000000", scene: 1, start: 0 }], scenes: 2,
};

describe("고른 것에만 보정", () => {
  it("고른 요소에만 남고, 되돌리면 지워진다", () => {
    const out = adjustLayers([rect("a", 0), rect("b", 200)], new Set(["a"]), { brightness: -40 });
    expect(out[0].adjust?.brightness).toBe(-40);
    expect(out[1].adjust).toBeUndefined();
    expect(toneLayer(out[0])).toMatchObject({ fill: toneColor("#c86432", out[0].adjust!) });
    expect(toneLayer(out[1])).toBe(out[1]);
    expect(adjustLayers(out, new Set(["a"]), { ...NEUTRAL })[0].adjust).toBeNull();
    expect(adjustLayers([rect("a", 0)], new Set(["a"]), { black: 255 - 1, white: 100 })[0].adjust).toMatchObject({ black: 99, white: 100 });
  });

  it("화면 거르개가 픽셀 계산과 같은 값을 낸다", () => {
    for (const patch of [{ brightness: 20, contrast: 30, gamma: 1.5 }, { saturation: -60 }, { grayscale: true }, { invert: true }, { tint: "cyan" as const }, { black: 30, white: 200, saturation: 40, invert: true }]) {
      const a = { ...NEUTRAL, ...patch }, f = adjustFilter(a);
      let c = [200, 100, 50].map((v) => f.table[v]);
      for (const m of f.matrices) c = [0, 1, 2].map((r) => Math.min(1, Math.max(0, m[r * 5] * c[0] + m[r * 5 + 1] * c[1] + m[r * 5 + 2] * c[2] + m[r * 5 + 4])));
      const want = applyAdjust({ width: 1, height: 1, data: new Uint8ClampedArray([200, 100, 50, 255]) }, a).data;
      c.forEach((v, i) => expect(Math.abs(v * 255 - want[i])).toBeLessThan(1.5));
    }
  });
});

describe("한 장으로 붙은 모식도", () => {
  it("물체마다 장면이 되고 화살표는 물체에 이어진다", () => {
    const part = takeApart({ layers: [rect("under", 0), photo, rect("over", 0)], links: [], scenes: [] }, photo, got, (n) => `장면 ${n}`, null);
    expect(part.scenes.map((s) => s.name)).toEqual(["장면 1", "장면 2"]);
    expect(part.layers.map((l) => l.kind)).toEqual(["rect", "image", "image", "image", "arrow", "rect"]);
    expect(part.layers[1]).toMatchObject({ x: 200, y: 100, w: 100, h: 100, scene: part.scenes[0].id });
    expect(part.links.map((k) => [k.end, k.to])).toEqual([["start", part.layers[1].id], ["end", part.layers[2].id]]);
    const typed = typeLine(part.layers, part.layers[3] as ImageLayer, "은 나선체").find((l) => l.kind === "text")!;
    expect(typed).toMatchObject({ text: "은 나선체", bold: true, color: "#111111", scene: part.scenes[1].id, name: "Scene title" });
    const b = layerBox(typed, null);
    expect(b.x + b.w / 2).toBeCloseTo(100 + 1000 * 0.75, 3);
  });

  it("이미 장면에 든 사진은 그 장면 안에서만 나뉜다", () => {
    const own = { ...photo, scene: "s1" };
    const part = takeApart({ layers: [own], links: [], scenes: [] }, own, got, String, null);
    expect(part.scenes).toEqual([]);
    expect(new Set(part.layers.map((l) => l.scene))).toEqual(new Set(["s1"]));
  });
});

describe("장면마다 따로 그림", () => {
  const spec: ImageEditSpec = { ...emptySpec(), content: "illustration", layers: [rect("a", 100, "s1"), rect("b", 900, "s2")], calibration: { pixel_size: 2, unit: "nm" },
    scenes: ["s1", "s2"].map((id, i) => ({ id, name: id, kind: "step", x: 100 + i * 800, y: 100, w: 100, h: 50, chain: true, arts: [] })) };
  it("그 장면만 새 종이 가운데에 크게 놓인다", () => {
    const page = scenePage(spec, spec.scenes[1]);
    expect(Math.max(page.width, page.height)).toBe(1600);
    expect(page.spec.layers).toHaveLength(1);
    const b = layerBox(page.spec.layers[0], null);
    expect(b.x + b.w / 2).toBeCloseTo(page.width / 2, 0);
    expect(b.y + b.h / 2).toBeCloseTo(page.height / 2, 0);
    const k = b.w / 100;
    expect(page.spec.layers[0]).toMatchObject({ width: 2 * k });
    expect(page.spec.calibration!.pixel_size).toBeCloseTo(2 / k);
    expect(page.spec.scenes[0].chain).toBe(false);
    expect(spec.layers).toHaveLength(2);
  });
  it("같은 그림에서 나온 것끼리, 장면마다 가장 최근 것", () => {
    const doc = (id: number, set: ImageEditSpec["set"]) => ({ id, spec: { ...emptySpec(), set } }) as ImageDoc;
    const { whole, pages } = pagesOf([doc(1, null), doc(5, { of: 1, index: 2, name: "" }), doc(3, { of: 1, index: 1, name: "" }), doc(4, { of: 1, index: 2, name: "" }), doc(9, { of: 8, index: 1, name: "" })], 1);
    expect(whole!.id).toBe(1);
    expect(pages.map((d) => d.id)).toEqual([3, 5]);
  });
});
