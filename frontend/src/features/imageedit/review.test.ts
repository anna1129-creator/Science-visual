import { describe, expect, it } from "vitest";
import { dragEdge } from "@/features/figure/VectorImport";
import { layerBox, moveLayer } from "./geometry";
import { colorKey, layerTitle, mainColor, pieces } from "./naming";
import { importReport } from "./OriginView";
import { inBox, reorder, sameAs } from "./pick";
import { transformLayer } from "./transform";
import type { ImageLayer, Layer, RectLayer } from "./types";

const BASE = { name: "", visible: true, locked: false, opacity: 1 };
const rect = (id: string, x: number, color = "#ff0000", extra: Partial<RectLayer> = {}): Layer => ({ ...BASE, id, kind: "rect", x, y: 0, w: 10, h: 10, color, width: 1, fill: null, dash: false, ...extra } as Layer);
const image = (extra: Partial<ImageLayer> = {}): ImageLayer => ({ ...BASE, id: "i", kind: "image", src: "a".repeat(64), role: "photo", x: 10, y: 20, w: 40, h: 20, rotation: 0, flip_h: false, flip_v: false, ...extra });
const t = ((key: string, p?: Record<string, unknown>) => (p ? `${key}(${Object.values(p).join(",")})` : key)) as never;

describe("names people use", () => {
  it.each([["#ffffff", "white", null], ["#000000", "black", null], ["#808080", "gray", null], ["#1f77b4", "blue", null], ["#2ca02c", "green", null], ["#ff7f0e", "orange", null], ["#d62728", "red", null], ["#9467bd", "purple", null], ["#87ceeb", "sky", null], ["#000080", "navy", null], ["#8c564b", "brown", null]])("%s is %s", (hex, key, shade) => {
    expect(colorKey(hex)).toMatchObject({ key });
    if (shade === null && key !== "gray") expect(colorKey(hex).shade === "dark").toBe(false);
  });
  it("titles a layer by its own name, then its text, then colour and kind", () => {
    expect(layerTitle(rect("a", 0, "#ff0000", { name: "축" }), t)).toBe("축");
    expect(layerTitle(rect("a", 0), t)).toBe("ie.layerTitle(cn.red,ie.kind.rect)");
    expect(layerTitle(image({ role: "points" }), t)).toBe("ie.image.points");
    expect(mainColor(rect("a", 0, "#ff0000", { fill: "#00FF00" }))).toBe("#00ff00");
    expect(pieces("M0 0 L1 1 M2 2 L3 3")).toBe(2);
  });
});

describe("picking many at once", () => {
  const layers = [rect("a", 0), rect("b", 20), rect("c", 40, "#0000ff"), rect("lock", 5, "#ff0000", { locked: true })];
  it("takes only what is fully inside the dragged box, never locked or hidden ones", () => {
    expect(inBox(layers, { x: -2, y: -2, w: 34, h: 14 }, null)).toEqual(["a", "b"]);
    expect(inBox(layers, { x: -2, y: -2, w: 28, h: 14 }, null)).toEqual(["a"]); // b 는 걸치기만
  });
  it("selects the same colour or kind", () => {
    expect(sameAs(layers, [layers[0]], "both")).toEqual(["a", "b"]);
    expect(sameAs(layers, [layers[0]], "kind")).toEqual(["a", "b", "c"]);
    expect(sameAs([...layers, image()], [image()], "color")).toEqual([]);
  });
  it("reorders and keeps the order among the chosen", () => {
    const ids = (l: Layer[]) => l.map((x) => x.id).join("");
    const four = ["a", "b", "c", "d"].map((id) => rect(id, 0));
    expect(ids(reorder(four, ["a", "c"], "front"))).toBe("bdac");
    expect(ids(reorder(four, ["b", "d"], "back"))).toBe("bdac");
    expect(ids(reorder(four, ["a", "b"], "forward"))).toBe("cabd");
    expect(ids(reorder(four, ["a", "b"], "backward"))).toBe("abcd");
  });
});

describe("picture layers", () => {
  it("moves, scales, turns and flips like other layers", () => {
    expect(layerBox(image(), null)).toEqual({ x: 10, y: 20, w: 40, h: 20 });
    expect(transformLayer(image(), { kind: "scale", ox: 10, oy: 20, sx: 2, sy: 1.5 })).toMatchObject({ x: 10, y: 20, w: 80, h: 30 });
    const turned = moveLayer(image(), { kind: "rotate", turns: 1 } as never, 100, 50);
    const b = layerBox(turned, null);
    expect(b.w).toBeCloseTo(20);
    expect(b.h).toBeCloseTo(40);
  });
});

describe("import report and page box", () => {
  it("warns only when something is missing", () => {
    const origin = { sha256: "a", page: 0, region: null, points: 80051, traced: 0, skipped: 0, truncated: 0, checked: false };
    expect(importReport(origin, [image(), image({ role: "points" })])).toEqual([{ key: "vi.report.points", count: 80051, warn: false }, { key: "vi.report.photos", count: 1, warn: false }]);
    expect(importReport({ ...origin, truncated: 3 }, []).some((r) => r.warn)).toBe(true);
  });
  it("drags one edge and survives turning inside out", () => {
    const r = { x: 0.2, y: 0.2, w: 0.4, h: 0.4 };
    const wide = dragEdge(r, "e", { x: 0.9, y: 0 });
    expect(wide).toMatchObject({ x: 0.2, y: 0.2 });
    expect(wide.w).toBeCloseTo(0.7);
    expect(wide.h).toBeCloseTo(0.4);
    const flipped = dragEdge(r, "w", { x: 0.8, y: 0 });
    expect(flipped.x).toBeCloseTo(0.6);
    expect(flipped.w).toBeCloseTo(0.2);
  });
});
