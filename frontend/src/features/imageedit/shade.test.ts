import { describe, expect, it } from "vitest";
import { variantsFor } from "./designs";
import { baseColor, isShaded, reshade } from "./shade";
import type { Layer } from "./types";

const face = (id: string, fill: string, group: string | null = "g"): Layer =>
  ({ id, kind: "path", name: "", group, visible: true, locked: false, opacity: 1, d: "M0 0 L10 0 L10 10 Z", fill, color: "#6f6647", width: 0, dash: false }) as unknown as Layer;
const solid = [face("a", "#9b8f6b"), face("b", "#f9e6ac"), face("c", "#fdf6e0")];
const sum = (h: string) => [1, 3, 5].reduce((s, i) => s + parseInt(h.slice(i, i + 2), 16), 0);

describe("명암이 있는 그림", () => {
  it("한 묶음에 밝기가 다른 칠이 셋 이상일 때만", () => {
    expect(isShaded(solid)).toBe(true);
    expect(isShaded(solid.slice(0, 2))).toBe(false);
    expect(isShaded([...solid, face("d", "#111111", "other")])).toBe(false);
    expect(isShaded([])).toBe(false);
  });
  it("새 색으로 바꿔도 어두운 면은 어둡고 밝은 면은 밝게", () => {
    const fills = solid.map(reshade(solid, "#0072b2")).map((l) => (l as { fill: string }).fill);
    expect(baseColor(solid)).toBe("#f9e6ac");
    expect(fills[1]).toBe("#0072b2");
    expect(sum(fills[0])).toBeLessThan(sum(fills[1]));
    expect(sum(fills[2])).toBeGreaterThan(sum(fills[1]));
  });
  it("디자인 예시의 색도 명암을 지킨다", () => {
    const colors = variantsFor(solid, []).filter((v) => v.label === "ds.color");
    expect(colors.length).toBeGreaterThan(3);
    for (const v of colors) expect(new Set(solid.map((l) => (v.apply(l) as { fill: string }).fill)).size).toBe(3);
    expect(variantsFor(solid, []).some((v) => v.key.startsWith("shape") || v.key === "solid")).toBe(false);
  });
});
