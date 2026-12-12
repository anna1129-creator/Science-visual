import { describe, expect, it } from "vitest";
import { constrain, snapDelta, snapLines, unionBox } from "./geometry";
import { defaultStyle, styleValue, visibleKeys, withStyle } from "./style";
import type { Layer } from "./types";

const LAYER = { name: "", visible: true, locked: false, opacity: 1 };

describe("smart guides", () => {
  it("snaps the nearest edge or centre within tolerance", () => {
    const { xs, ys } = snapLines([{ x: 100, y: 100, w: 50, h: 20 }], 400, 300);
    // 상자 왼쪽(10+87=97)이 다른 레이어 왼쪽 100 에 3px 차이 → 붙음
    const s = snapDelta({ x: 10, y: 10, w: 20, h: 20 }, 87, 0, xs, ys, 4);
    expect(s).toEqual({ dx: 90, dy: 0, vx: 100, hy: null });
    // 가운데(140+10=150)가 그림 가운데 150 → 위아래도 가운데
    const c = snapDelta({ x: 0, y: 0, w: 20, h: 20 }, 190, 141, xs, ys, 4);
    expect(c.dx).toBe(190);
    expect([c.dy, c.hy]).toEqual([140, 150]);
    expect(snapDelta({ x: 0, y: 0, w: 20, h: 20 }, 50, 50, xs, ys, 4)).toEqual({ dx: 50, dy: 50, vx: null, hy: null });
  });

  it("union box", () => {
    expect(unionBox([{ x: 0, y: 5, w: 10, h: 10 }, { x: 20, y: 0, w: 5, h: 5 }])).toEqual({ x: 0, y: 0, w: 25, h: 15 });
    expect(unionBox([])).toBeNull();
  });

  it("shift: 45°, square, one axis", () => {
    const a = constrain({ x: 0, y: 0 }, { x: 10, y: 9 }, "angle");
    expect(a.x).toBeCloseTo(a.y, 6);
    const flat = constrain({ x: 0, y: 0 }, { x: 10, y: 1 }, "angle");
    expect(flat.y).toBe(0);
    expect(flat.x).toBeCloseTo(Math.hypot(10, 1), 5);
    expect(constrain({ x: 5, y: 5 }, { x: -5, y: 8 }, "square")).toEqual({ x: -5, y: 15 });
    expect(constrain({ x: 0, y: 0 }, { x: 3, y: 9 }, "axis")).toEqual({ x: 0, y: 9 });
  });
});

describe("options bar style", () => {
  const text: Layer = { ...LAYER, id: "t", kind: "text", x: 0, y: 0, text: "a", size: 30, color: "#ff0000", bold: true, italic: false, font: "serif", background: null };
  const line: Layer = { ...LAYER, id: "l", kind: "line", x1: 0, y1: 0, x2: 1, y2: 1, color: "#00ff00", width: 7, head: 0, dash: false, both: false };

  it("shows the keys of the chosen kinds in a fixed order", () => {
    expect(visibleKeys(["line"])).toEqual(["color", "width", "dash", "opacity"]);
    expect(visibleKeys(["text", "line"])).toEqual(["color", "opacity"]); // 섞어 고르면 모두에 있는 것만
    expect(visibleKeys(["line", "path", "image"])).toEqual(["color", "width", "dash", "opacity"]);
  });

  it("reads from the first layer that has the key, else the default", () => {
    const style = defaultStyle(1000);
    expect(styleValue([text, line], style, "width")).toBe(7);
    expect(styleValue([text], style, "width")).toBe(style.width);
    expect(styleValue([text, line], style, "color")).toBe("#ff0000");
  });

  it("applies a key only where the kind has it", () => {
    expect(withStyle(line, "size", 99)).toBe(line);
    expect(withStyle(text, "size", 99)).toMatchObject({ size: 99 });
    expect(defaultStyle(1000)).toMatchObject({ width: 5, head: 25, size: 56 });
  });
});
