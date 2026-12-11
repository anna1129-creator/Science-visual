import { describe, expect, it } from "vitest";
import { applyRelayout, applyRestyle, nearestLegend } from "./chartEdits";
import type { ChartSpec } from "./chartTypes";

const SPEC = {
  id: "c", table_id: "0123456789ab", kind: "line", x: "t", log_x: false, log_y: true, x_range: null, y_range: null, filters: [],
  series: [{ y: "a", label: "", color: "#000000", error: null, visible: true }, { y: "b", label: "", color: "#111111", error: null, visible: false },
    { y: "c", label: "", color: "#222222", error: null, visible: true }],
  texts: { title: "", title_on: true, x_label: "", y_label: "", axis_labels_on: true, legend_on: true, legend_position: "upper right", caption: "", caption_on: false },
  style: { theme: "light", font_size: 12, grid: true, line_width: 2, marker_size: 6, bins: 30 }, stats: { mean_line: false, fit: "none" }, animate: { enabled: false, seconds: 6 },
} as ChartSpec;

describe("그래프 캔버스에서 바로 고치기", () => {
  it("제목 · 축 이름 글", () => {
    const out = applyRelayout(SPEC, { "title.text": "Growth", "yaxis.title.text": "Length [nm]" })!;
    expect(out.texts.title).toBe("Growth");
    expect(out.texts.y_label).toBe("Length [nm]");
  });

  it("끌어서 확대한 범위(로그 축은 지수 → 값), 두 번 누르면 자동", () => {
    const out = applyRelayout(SPEC, { "xaxis.range[0]": 4, "xaxis.range[1]": 1, "yaxis.range[0]": 0, "yaxis.range[1]": 2 })!;
    expect(out.x_range).toEqual([1, 4]);
    expect(out.y_range).toEqual([1, 100]);
    expect(applyRelayout(out, { "xaxis.autorange": true, "yaxis.autorange": true })!.x_range).toBeNull();
    expect(applyRelayout(SPEC, { dragmode: "pan" })).toBeNull();
  });

  it("범례 자리 · 이름", () => {
    expect(nearestLegend(0.1, 0.2)).toBe("lower left");
    expect(nearestLegend(1.1, 0.5)).toBe("outside");
    const out = applyRestyle(SPEC, { name: ["second shown"] }, [1])!;
    expect(out.series.map((s) => s.label)).toEqual(["", "", "second shown"]);
  });
});
