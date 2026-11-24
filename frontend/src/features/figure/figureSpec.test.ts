import { describe, expect, it } from "vitest";
import type { FigureSpec } from "@/lib/api/types";
import { annotation, emptyPanel, fitPanels, toPanel } from "./figureSpec";

const base: FigureSpec = {
  width_mm: 180, height_mm: 120, dpi: 300, rows: 1, cols: 1, font_pt: 8, background: "#ffffff", text_color: "#000000",
  panels: [], legend: [], legend_position: "bottom",
};

describe("figure spec helpers", () => {
  it("adds panels to fill the grid with unique ids", () => {
    const spec = fitPanels(base, 2, 2)!;
    expect(spec.panels.map((p) => p.id)).toEqual(["p1", "p2", "p3", "p4"]);
    expect(fitPanels(spec, 1, 2)!.panels).toHaveLength(2);
  });

  it("refuses to shrink when a panel with content would be dropped", () => {
    const spec = fitPanels(base, 1, 2)!;
    spec.panels[1] = { ...spec.panels[1], annotations: [annotation("text", 0.1, 0.1)] };
    expect(fitPanels(spec, 1, 1)).toBeNull();
  });

  it("maps a click to panel fractions", () => {
    const at = toPanel([0.1, 0.2, 0.5, 0.6], 0.3, 0.4)!;
    expect(at.x).toBeCloseTo(0.5);
    expect(at.y).toBeCloseTo(0.5);
    expect(toPanel([0.1, 0.2, 0.5, 0.6], 0.9, 0.4)).toBeNull();
  });

  it("empty panel matches the server defaults", () => {
    const p = emptyPanel(0);
    expect(p.source.kind).toBe("empty");
    expect(p.scale_bar).toEqual({ show: false, length: 1, unit: "", position: "lower right", color: "#ffffff" });
    expect(annotation("arrow", 0, 0, { x: 1, y: 1 })).toMatchObject({ x2: 1, y2: 1 });
  });
});
