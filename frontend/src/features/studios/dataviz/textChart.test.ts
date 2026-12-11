import { describe, expect, it } from "vitest";
import type { TableMeta } from "./chartTypes";
import { chartFromSuggestion, verifiedCsv, type TextChartResult } from "./textChart";

const cell = (value: number | string, verified: boolean) => ({ value, quote: "q", page: null, verified, verified_page: verified ? 1 : null, reason: verified ? null : "value_not_in_quote" });
const RESULT: TextChartResult = {
  columns: [{ key: "time", name: "Time", unit: "min", kind: "number" }, { key: "length", name: "Length, rod", unit: "nm", kind: "number" }],
  rows: [
    { cells: { time: cell(10, true), length: cell(52, true) } },
    { cells: { time: cell(20, true), length: cell(70, false) } },
    { cells: { time: cell(40, false) } },
  ],
  chart: { kind: "bar", x: "time", y: ["length"], title: "Length" },
  notes: "",
  counts: { cells: 5, verified: 3 },
};

describe("글 → 표", () => {
  it("확인된 값만 CSV 에 넣고, 확인된 값이 없는 줄은 뺀다", () => {
    const { csv, rows } = verifiedCsv(RESULT);
    expect(csv).toBe('Time [min],"Length, rod [nm]"\n10,52\n20,\n');
    expect(rows).toBe(2);
  });

  it("추천 그래프를 올린 표의 열 순서에 맞춘다", () => {
    const table = { id: "0123456789ab", file: "t.csv", ext: "csv", sha256: "x", rows: 2, created_at: "",
      columns: [{ key: "time_min", name: "Time", unit: "min", dtype: "number", missing: 0 }, { key: "length_rod_nm", name: "Length, rod", unit: "nm", dtype: "number", missing: 1 }] } as TableMeta;
    const chart = chartFromSuggestion(table, RESULT, 0);
    expect(chart.kind).toBe("bar");
    expect(chart.x).toBe("time_min");
    expect(chart.series.map((s) => s.y)).toEqual(["length_rod_nm"]);
    expect(chart.texts.title).toBe("Length");
  });
});
