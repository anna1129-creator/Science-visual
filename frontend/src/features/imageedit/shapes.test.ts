import { describe, expect, it } from "vitest";
import { applyVariant, candidateColors, figurePalette, swapShape, variantsFor } from "./designs";
import { hitLayer, layerBox, shiftLayer } from "./geometry";
import { findLinks, followLinks, keepCentered, linkStatus, makeLink, snapDependent, withGroups } from "./links";
import { anchors, deleteNode, formatPath, hitPath, mapPath, moveNode, nearestSegment, parsePath, pathBox, shapeD, splitSegment, toggleSmooth } from "./pathData";
import { scaleFromHandle, toPath, transformLayer } from "./transform";
import type { Layer, PathLayer, TextLayer } from "./types";

const BASE = { name: "", visible: true, locked: false, opacity: 1 };
const path = (d: string, extra: Partial<PathLayer> = {}): PathLayer => ({ ...BASE, id: "p", kind: "path", d, color: "#000000", width: 2, fill: null, dash: false, ...extra });
const ctx = { cal: null };

describe("path data", () => {
  it("parses, formats and keeps the server rules (M first, extra M numbers are lines)", () => {
    expect(parsePath("M0 0 1 1 C1 1 2 2 3 3 Z")).toEqual([{ c: "M", p: [0, 0] }, { c: "L", p: [1, 1] }, { c: "C", p: [1, 1, 2, 2, 3, 3] }, { c: "Z", p: [] }]);
    expect(parsePath("L0 0")).toEqual([]);
    expect(formatPath(parsePath("M0.004 1.2345 L-0 3"))).toBe("M0 1.23 L0 3");
  });

  it("moves, measures and hits", () => {
    const d = "M0 0 L10 0 L10 10 L0 10 Z";
    expect(pathBox(mapPath(d, (x, y) => ({ x: x + 5, y: y * 2 })))).toEqual({ x: 5, y: 0, w: 10, h: 20 });
    expect(hitPath(d, true, { x: 5, y: 5 }, 1)).toBe(true); // 칠한 안쪽
    expect(hitPath(d, false, { x: 5, y: 5 }, 1)).toBe(false); // 칠 없으면 선 가까이만
    expect(hitPath(d, false, { x: 5, y: 0.5 }, 1)).toBe(true);
  });

  it("edits points: move with handles, delete, split, smooth", () => {
    const segs = parsePath("M0 0 C0 10 10 10 10 0 L20 0");
    const moved = moveNode(segs, 1, "anchor", { x: 12, y: 2 });
    expect(moved[1].p).toEqual([0, 10, 12, 12, 12, 2]); // 끝점과 붙은 조절점이 같이
    expect(anchors(deleteNode(segs, 1))).toHaveLength(2);
    expect(deleteNode(parsePath("M0 0 L1 1"), 1)).toHaveLength(2); // 2점 아래로는 안 줄임
    const split = splitSegment(segs, 2, 0.5);
    expect(split[2]).toEqual({ c: "L", p: [15, 0] });
    const near = nearestSegment(segs, { x: 15, y: 1 })!;
    expect(near.i).toBe(2);
    const smooth = toggleSmooth(parsePath("M0 0 L10 0 L20 10"), 1);
    expect(smooth.map((s) => s.c)).toEqual(["M", "C", "C"]);
    expect(toggleSmooth(smooth, 1).map((s) => s.c)).toEqual(["M", "L", "L"]);
  });

  it("shape presets fit the box", () => {
    for (const s of ["triangle", "diamond", "pentagon", "hexagon", "star", "rounded", "cross"] as const) {
      const b = pathBox(shapeD(s, { x: 10, y: 20, w: 100, h: 50 }));
      expect(b.x).toBeGreaterThanOrEqual(9.9);
      expect(b.x + b.w).toBeLessThanOrEqual(110.1);
      expect(b.y + b.h).toBeLessThanOrEqual(70.1);
    }
  });
});

describe("geometry with paths", () => {
  it("box, hit and shift", () => {
    const p = path("M0 0 L10 0", { width: 4 });
    expect(layerBox(p, null)).toEqual({ x: -2, y: -2, w: 14, h: 4 });
    expect(hitLayer([p], { x: 5, y: 1 }, null, 1)?.id).toBe("p");
    expect(hitLayer([p], { x: 5, y: 8 }, null, 1)).toBeNull();
    expect((shiftLayer(p, 3, 4) as PathLayer).d).toBe("M3 4 L13 4");
  });
});

describe("transform", () => {
  it("scales from the opposite handle and rotates text", () => {
    const box = { x: 0, y: 0, w: 10, h: 10 };
    const c = scaleFromHandle(box, "se", { x: 20, y: 30 }, false, false);
    expect(c).toEqual({ kind: "scale", ox: 0, oy: 0, sx: 2, sy: 3 });
    expect(scaleFromHandle(box, "e", { x: 20, y: 99 }, false, false)).toMatchObject({ sx: 2, sy: 1 });
    expect(scaleFromHandle(box, "se", { x: 20, y: 30 }, true, false)).toMatchObject({ sx: 3, sy: 3 });
    const p = transformLayer(path("M0 0 L10 10"), c) as PathLayer;
    expect(p.d).toBe("M0 0 L20 30");
    const text: Layer = { ...BASE, id: "t", kind: "text", x: 10, y: 0, text: "a", size: 10, color: "#000000", bold: false, italic: false, font: "sans", background: null };
    const turned = transformLayer(text, { kind: "rotate", cx: 0, cy: 0, deg: 90 });
    expect(turned).toMatchObject({ rotation: 90 });
    expect((turned as { x: number }).x).toBeCloseTo(0, 6);
  });

  it("rotating a box turns it into a path", () => {
    const rect: Layer = { ...BASE, id: "r", kind: "rect", x: 0, y: 0, w: 10, h: 10, color: "#000000", width: 1, fill: "#ff0000" };
    expect(transformLayer(rect, { kind: "rotate", cx: 5, cy: 5, deg: 45 }).kind).toBe("path");
    expect(toPath(rect)).toMatchObject({ kind: "path", fill: "#ff0000" });
  });
});

describe("design options", () => {
  const shape = path("M0 0 L10 0 L10 10 Z", { fill: "#0072b2", color: "#0072b2" });
  it("offers colours from the figure first, without the current one", () => {
    expect(figurePalette([shape, path("M0 0 L1 1", { id: "q", color: "#d55e00" })])).toEqual(["#0072b2", "#d55e00"]);
    expect(candidateColors("#0072b2", ["#0072b2", "#d55e00"], 0, 2)).toEqual(["#d55e00", "#000000"]);
  });

  it("changes only the selected element", () => {
    const other = path("M0 0 L5 5", { id: "o" });
    const vs = variantsFor([shape], figurePalette([shape, other]));
    const outline = vs.find((v) => v.key === "outline")!;
    const next = applyVariant([shape, other], ["p"], outline);
    expect(next[0]).toMatchObject({ fill: null });
    expect(next[1]).toBe(other); // 다른 요소는 그대로(같은 객체)
    expect(vs.some((v) => v.key === "shapestar")).toBe(true);
  });

  it("swaps each marker of a marker group to the new shape", () => {
    const markers = path("M0 0 L2 0 L2 2 Z M10 10 L12 10 L12 12 Z");
    const swapped = swapShape(markers, "diamond") as PathLayer;
    expect(parsePath(swapped.d).filter((s) => s.c === "M")).toHaveLength(2);
  });

  it("panel label forms", () => {
    const label: Layer = { ...BASE, id: "t", kind: "text", x: 0, y: 0, text: "a", size: 10, color: "#000000", bold: true, italic: false, font: "sans", background: null };
    const forms = variantsFor([label], []).filter((v) => v.key.startsWith("panel")).map((v) => (v.apply(label) as { text: string }).text);
    expect(forms).toEqual(["A", "(a)", "A."]);
  });
});

describe("links and groups", () => {
  const box: Layer = { ...BASE, id: "box", kind: "rect", x: 100, y: 100, w: 50, h: 50, color: "#000000", width: 0, fill: "#cccccc" };
  const arrow: Layer = { ...BASE, id: "arr", kind: "arrow", x1: 0, y1: 0, x2: 125, y2: 100, color: "#000000", width: 2, head: 10, dash: false, both: false };
  it("follow moves the arrow end with its target; stay breaks and warns", () => {
    const link = makeLink("k", arrow, box, "end", ctx);
    expect(link).toMatchObject({ fx: 0.5, fy: 0 });
    expect(linkStatus(link, [box, arrow], ctx)).toBe("ok");
    const moved = shiftLayer(box, 20, 10);
    const after = followLinks([moved, arrow], [link], ["box"], ctx);
    expect(after[1]).toMatchObject({ x2: 145, y2: 110, x1: 0, y1: 0 });
    const stay = { ...link, mode: "stay" as const };
    const kept = followLinks([moved, arrow], [stay], ["box"], ctx);
    expect(linkStatus(stay, kept, ctx)).toBe("broken");
    expect(snapDependent(arrow, stay, moved, ctx)).toMatchObject({ x2: 145, y2: 110 });
    expect(linkStatus(link, [arrow], ctx)).toBe("missing");
  });

  it("moving the dependent itself breaks the link instead of snapping back", () => {
    const link = makeLink("k", arrow, box, "end", ctx);
    const dragged = shiftLayer(arrow, 30, 0);
    const out = followLinks([box, dragged], [link], ["arr"], ctx);
    expect(out[1]).toBe(dragged);
    expect(linkStatus(link, out, ctx)).toBe("broken");
  });

  const label: TextLayer = { ...BASE, id: "t", kind: "text", x: 110, y: 110, text: "A", size: 20, color: "#000000", bold: false, italic: false, font: "sans", background: null };

  it("the arrow follows a text target at the new place, not the old one", () => {
    const at = layerBox(label, null);
    const tip = { ...arrow, x2: at.x, y2: at.y } as Layer;
    const link = makeLink("k", tip, label, "end", ctx);
    const moved = shiftLayer(label, 40, 25);
    const out = followLinks([moved, tip], [link], ["t"], ctx);
    expect(out[1]).toMatchObject({ x2: at.x + 40, y2: at.y + 25 });
    expect(linkStatus(link, out, ctx)).toBe("ok");
  });

  it("editing the words or the size of a linked label keeps its centre; a broken one is left alone", () => {
    const link = makeLink("k", label, box, "all", ctx);
    const edited = { ...label, text: "A longer label", size: 12 };
    expect(linkStatus(link, [box, edited], ctx)).toBe("broken");
    const out = keepCentered([box, label], [box, edited], [link], ctx);
    expect(linkStatus(link, out, ctx)).toBe("ok");
    expect(out[1]).toMatchObject({ text: "A longer label", size: 12 });
    const far = shiftLayer(label, 200, 0) as TextLayer;
    const farEdited = { ...far, text: "B!" };
    expect(keepCentered([box, far], [box, farEdited], [link], ctx)[1]).toBe(farEdited);
    const dragged = shiftLayer(label, 30, 0);
    expect(keepCentered([box, label], [box, dragged], [link], ctx)[1]).toBe(dragged);
  });

  it("finds arrow ends on shapes and groups expand the selection", () => {
    const found = findLinks([box, arrow], [], ctx, 1000 * 1000, () => "n");
    expect(found).toHaveLength(1);
    expect(found[0]).toMatchObject({ from: "arr", to: "box", end: "end" });
    const a = { ...box, group: "g" }, b = { ...arrow, group: "g" };
    expect(withGroups(["box"], [a, b]).sort()).toEqual(["arr", "box"]);
  });
});
