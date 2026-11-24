import { describe, expect, it } from "vitest";
import { toApiError } from "./api/client";
import { COLOR_MAP_STOPS, colorize, cssGradient, hexToRgb, NAN_COLOR, sample } from "./colormaps";
import { clamp, formatBytes, formatCount, formatNumber, parseFinite } from "./format";
import { COLOR_MAPS } from "./api/types";

describe("formatNumber", () => {
  it.each([
    [0, "0"],
    [1.5, "1.5"],
    [101325, "101325"],
    [0.001, "0.001"],
    [1234567, "1.2346e6"],
    [0.0000123, "1.2300e-5"],
    [-2.5, "-2.5"],
    [1 / 3, "0.333333"],
  ])("%s → %s", (value, text) => {
    expect(formatNumber(value)).toBe(text);
  });

  it("special values", () => {
    expect(formatNumber(null)).toBe("—");
    expect(formatNumber(Number.NaN)).toBe("NaN");
    expect(formatNumber(Number.POSITIVE_INFINITY)).toBe("∞");
    expect(formatNumber(Number.NEGATIVE_INFINITY)).toBe("−∞");
  });
});

describe("parseFinite", () => {
  it.each(["1", "-1.5", "+2", ".5", "3.", "1e3", "-2.5E-4", " 7 "])("accepts %s", (text) => {
    expect(parseFinite(text)).toBe(Number(text.trim()));
  });

  it.each(["", "abc", "1e", "1,5", "Infinity", "NaN", "0x10", "1e400", "--1"])("rejects %s", (text) => {
    expect(parseFinite(text)).toBeNull();
  });
});

describe("other formats", () => {
  it("formatBytes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });

  it("formatCount", () => {
    expect(formatCount(1234567)).toBe("1,234,567");
    expect(formatCount(12)).toBe("12");
  });

  it("clamp", () => {
    expect(clamp(5, 0, 1)).toBe(1);
    expect(clamp(-5, 0, 1)).toBe(0);
    expect(clamp(0.5, 0, 1)).toBe(0.5);
  });
});

describe("colormaps", () => {
  it("every color map has stops", () => {
    for (const name of COLOR_MAPS) expect(COLOR_MAP_STOPS[name].length).toBeGreaterThanOrEqual(2);
  });

  it("hexToRgb", () => {
    expect(hexToRgb("#ff8000")).toEqual([1, 128 / 255, 0]);
  });

  it("ends are the first and last stop", () => {
    for (const name of COLOR_MAPS) {
      const stops = COLOR_MAP_STOPS[name];
      expect(sample(name, 0)).toEqual(hexToRgb(stops[0]));
      expect(sample(name, 1)).toEqual(hexToRgb(stops[stops.length - 1]));
    }
  });

  it("clamps outside 0..1", () => {
    expect(sample("viridis", -3)).toEqual(sample("viridis", 0));
    expect(sample("viridis", 7)).toEqual(sample("viridis", 1));
  });

  it("grayscale is linear", () => {
    expect(sample("grayscale", 0.25)).toEqual([0.25, 0.25, 0.25]);
  });

  it("viridis gets lighter", () => {
    const lum = (t: number) => sample("viridis", t).reduce((a, b) => a + b, 0);
    for (let t = 0.1; t <= 1; t += 0.1) expect(lum(t)).toBeGreaterThan(lum(t - 0.1));
  });

  it("colorize maps min and max to the ends", () => {
    const { colors } = colorize(new Float32Array([0, 10]), "grayscale", 0, 10);
    expect([...colors]).toEqual([0, 0, 0, 1, 1, 1]);
  });

  it("colorize counts NaN and out-of-range values", () => {
    const { colors, nan, outside } = colorize(new Float32Array([Number.NaN, -5, 5, 50]), "grayscale", 0, 10);
    expect(nan).toBe(1);
    expect(outside).toBe(2);
    expect([...colors.slice(0, 3)]).toEqual(NAN_COLOR);
    expect([...colors.slice(3, 6)]).toEqual([0, 0, 0]);
    expect([...colors.slice(9, 12)]).toEqual([1, 1, 1]);
  });

  it("colorize with zero span uses the middle color", () => {
    const { colors } = colorize(new Float32Array([3, 3]), "grayscale", 3, 3);
    expect([...colors]).toEqual([0.5, 0.5, 0.5, 0.5, 0.5, 0.5]);
  });

  it("NaN color is not on any color map end", () => {
    for (const name of COLOR_MAPS.filter((n) => n !== "grayscale")) {
      expect(sample(name, 0)).not.toEqual(NAN_COLOR);
      expect(sample(name, 1)).not.toEqual(NAN_COLOR);
    }
  });

  it("cssGradient lists every stop", () => {
    const css = cssGradient("viridis");
    expect(css.startsWith("linear-gradient(to top")).toBe(true);
    expect(css).toContain("#440154 0.0%");
    expect(css).toContain("#fde725 100.0%");
  });
});

describe("toApiError", () => {
  it("reads code and params", () => {
    const e = toApiError(409, { detail: { code: "scene_conflict", params: { current: 3 } } });
    expect([e.status, e.code, e.params]).toEqual([409, "scene_conflict", { current: 3 }]);
  });

  it("turns FastAPI validation errors into one code", () => {
    const e = toApiError(422, { detail: [{ loc: ["body", "name"], msg: "too short" }] });
    expect(e.code).toBe("validation");
    expect(e.params).toEqual({ field: "name", message: "too short" });
  });

  it("unknown bodies", () => {
    expect(toApiError(500, null).code).toBe("unknown");
    expect(toApiError(500, { detail: "boom" }).params).toEqual({ status: 500 });
  });
});
