import { describe, expect, it } from "vitest";
import type { AnalysisParams, Dataset, Series, Variable } from "@/lib/api/types";
import { analysisObject, binding, seriesObject } from "../state/defaults";
import { glyphBaseLength, glyphMatrices, segmentArrays, volumeBox } from "../viewport/shapes";
import { datasetSource, derivationSource } from "../viewport/geometryCache";
import { availableKinds, boundsCenter, defaultParams, diagonal, range, variableChoices } from "./analysisDefaults";
import { checkParams } from "./checkParams";
import { nextStep, timeSteps } from "./timeSteps";
import { Matrix4, Quaternion, Vector3 } from "three";

const v = (key: string, components = 1, extra: Partial<Variable> = {}): Variable =>
  ({
    key,
    name: key.split(":")[1],
    association: key.split(":")[0],
    unit: null,
    unit_source: null,
    components,
    dtype: "float64",
    count: 10,
    min: Array(components).fill(0),
    max: Array(components).fill(10),
    nan_count: 0,
    inf_count: 0,
    ...(components > 1 ? { magnitude: { min: 0, max: 5 } } : {}),
    ...extra,
  }) as Variable;

function dataset(variables: Variable[], extra: Record<string, unknown> = {}): Dataset {
  return {
    id: 7,
    filename: "flow.vtu",
    format: "vtu",
    status: "ready",
    meta: { kind: "mesh", vtk_type: "UnstructuredGrid", bounds: [0, 2, 0, 4, 0, 4], variables, coordinates: { columns: null } },
    display: { kind: "mesh", derived_at: "now", variables: [], time_steps: null },
    ...extra,
  } as unknown as Dataset;
}

describe("available analyses", () => {
  it("full VTK dataset", () => {
    expect(availableKinds(dataset([v("point:p"), v("point:U", 3)]))).toEqual(["threshold", "contour", "slice", "streamlines", "glyphs"]);
  });

  it("cell data only: no isosurface or streamlines", () => {
    expect(availableKinds(dataset([v("cell:id"), v("cell:C", 3)]))).toEqual(["threshold", "slice", "glyphs"]);
  });

  it("image data adds volume", () => {
    const d = dataset([v("point:f")]);
    d.meta!.vtk_type = "ImageData";
    expect(availableKinds(d)).toContain("volume");
  });

  it("CSV and unfinished data have none", () => {
    expect(availableKinds(dataset([v("point:p")], { format: "csv" }))).toEqual([]);
    expect(availableKinds(dataset([v("point:p")], { status: "processing" }))).toEqual([]);
  });

  it("no variables: slice only", () => {
    expect(availableKinds(dataset([]))).toEqual(["slice"]);
  });
});

describe("default params", () => {
  const d = dataset([v("cell:id"), v("point:p"), v("point:U", 3)]);

  it("threshold keeps the upper half of the first point scalar", () => {
    expect(defaultParams("threshold", d)).toEqual({ kind: "threshold", variable: "point:p", component: null, lower: 5, upper: 10 });
  });

  it("contour uses the middle value", () => {
    expect(defaultParams("contour", d)).toEqual({ kind: "contour", variable: "point:p", component: null, values: [5] });
  });

  it("slice goes through the center along x", () => {
    expect(defaultParams("slice", d)).toEqual({ kind: "slice", origin: [1, 2, 2], normal: [1, 0, 0] });
  });

  it("streamlines seed a sphere at the center", () => {
    const params = defaultParams("streamlines", d) as Extract<AnalysisParams, { kind: "streamlines" }>;
    expect(params.vector).toBe("point:U");
    expect(params.seed).toMatchObject({ kind: "sphere", center: [1, 2, 2], count: 50 });
    expect(params.seed.kind === "sphere" && params.seed.radius).toBeCloseTo(0.6);
    expect(params.integrator).toBe("rk4");
  });

  it("vector range uses magnitude", () => {
    expect(range(v("point:U", 3))).toEqual([0, 5]);
  });

  it("every default passes the client check", () => {
    for (const kind of availableKinds(d)) expect(checkParams(defaultParams(kind, d))).toBeNull();
  });

  it("variable choices follow the kind", () => {
    expect(variableChoices("contour", d).map((x) => x.key)).toEqual(["point:p", "point:U"]);
    expect(variableChoices("glyphs", d).map((x) => x.key)).toEqual(["point:U"]);
    expect(variableChoices("threshold", d).map((x) => x.key)).toEqual(["point:p", "point:U", "cell:id"]);
  });

  it("bounds helpers", () => {
    expect(boundsCenter(null)).toEqual([0, 0, 0]);
    expect(diagonal([0, 3, 0, 4, 0, 0])).toBe(5);
    expect(diagonal(null)).toBe(1);
  });
});

describe("checkParams", () => {
  it.each<[AnalysisParams, string | null]>([
    [{ kind: "threshold", variable: "point:p", component: null, lower: 2, upper: 1 }, "analysis.problem.range"],
    [{ kind: "contour", variable: "point:p", component: null, values: [] }, "analysis.problem.isovalues"],
    [{ kind: "slice", origin: [0, 0, 0], normal: [0, 0, 0] }, "analysis.problem.normal"],
    [
      { kind: "streamlines", vector: "point:U", seed: { kind: "sphere", center: [0, 0, 0], radius: 0, count: 5 }, direction: "both", integrator: "rk4", max_length: null },
      "analysis.problem.radius",
    ],
    [
      { kind: "streamlines", vector: "point:U", seed: { kind: "line", start: [0, 0, 0], end: [1, 0, 0], count: 2.5 }, direction: "both", integrator: "rk4", max_length: null },
      "analysis.problem.seedCount",
    ],
    [
      { kind: "streamlines", vector: "point:U", seed: { kind: "line", start: [0, 0, 0], end: [1, 0, 0], count: 3 }, direction: "both", integrator: "rk4", max_length: -1 },
      "analysis.problem.maxLength",
    ],
    [{ kind: "glyphs", vector: "point:U", max_count: 0 }, "analysis.problem.maxCount"],
    [{ kind: "volume", variable: "point:f", component: null }, null],
  ])("%o → %s", (params, problem) => {
    expect(checkParams(params)).toBe(problem);
  });
});

describe("scene objects for Phase 2", () => {
  const d = dataset([v("point:p"), v("point:U", 3)]);

  it("analysis object colors by the analyzed variable", () => {
    const obj = analysisObject(d, defaultParams("streamlines", d), "Streamlines");
    expect(obj.type).toBe("analysis");
    expect(obj.analysis?.dataset_id).toBe(7);
    expect(obj.data).toMatchObject({ dataset_id: 7, variable: "point:U", component: "magnitude", series_id: null });
  });

  it("slice object colors by the first variable", () => {
    const obj = analysisObject(d, defaultParams("slice", d), "Slice");
    expect(obj.data?.variable).toBe("point:p");
  });

  it("series object starts at the first step", () => {
    const series = { id: 3, name: "Run", dataset_ids: [7, 8], times: [0, 1] } as unknown as Series;
    const obj = seriesObject(series, d);
    expect(obj.name).toBe("Run");
    expect(obj.data).toMatchObject({ dataset_id: 7, series_id: 3, time_index: 0 });
  });

  it("binding defaults match the server", () => {
    expect(binding(1, null, 1)).toEqual({
      dataset_id: 1,
      variable: null,
      component: null,
      color_map: "viridis",
      range: { mode: "auto", min: null, max: null },
      point_size: 3,
      series_id: null,
      time_index: 0,
      line_width: 2,
      glyph_scale: 1,
    });
  });
});

describe("time steps", () => {
  it("CSV time column", () => {
    const d = dataset([], { display: { kind: "points", time_steps: { column: "time", values: [0, 0.5], counts: [1, 1], totals: [1, 1] } } });
    expect(timeSteps(binding(7, null, 1), d, null)).toEqual({ name: "time", values: [0, 0.5], labels: ["0", "0.5"] });
  });

  it("series without physical time", () => {
    const series = { id: 2, times: [null, null, null] } as unknown as Series;
    const steps = timeSteps({ ...binding(7, null, 1), series_id: 2 }, undefined, series)!;
    expect(steps.labels).toEqual(["#1", "#2", "#3"]);
    expect(steps.values).toEqual([null, null, null]);
  });

  it("no time", () => {
    expect(timeSteps(binding(7, null, 1), dataset([]), null)).toBeNull();
  });

  it("nextStep wraps around", () => {
    expect(nextStep(2, 3)).toBe(0);
    expect(nextStep(0, 3, -1)).toBe(2);
    expect(nextStep(0, 0)).toBe(0);
  });
});

describe("display sources", () => {
  it("dataset source key includes the time step", () => {
    const d = dataset([], { display: { kind: "points", derived_at: "D", variables: [], time_steps: { column: "t", values: [0, 1], counts: [1, 1], totals: [1, 1] } } });
    expect(datasetSource(d, 1)?.key).toBe("d7:D:t1");
    expect(datasetSource(d, 9)?.key).toBe("d7:D:t1");
    expect(datasetSource(d, 0)?.triangles).toBeNull();
  });

  it("no source for unfinished or empty results", () => {
    expect(datasetSource(dataset([], { status: "processing" }))).toBeNull();
    const derivation = { id: 1, status: "ready", display: { kind: "empty", derived_at: "x" } } as never;
    expect(derivationSource(derivation)).toBeNull();
  });

  it("derivation source exposes the right loaders", () => {
    const lines = derivationSource({ id: 4, status: "ready", display: { kind: "lines", derived_at: "x" } } as never)!;
    expect([lines.key, Boolean(lines.segments), Boolean(lines.triangles), Boolean(lines.volume)]).toEqual(["a4:x", true, false, false]);
    const volume = derivationSource({ id: 5, status: "ready", display: { kind: "volume", derived_at: "y" } } as never)!;
    expect(Boolean(volume.volume)).toBe(true);
  });
});

describe("shapes", () => {
  it("arrows point along the vector with length ∝ magnitude", () => {
    const { matrices, hidden } = glyphMatrices(new Float32Array([1, 2, 3, 0, 0, 0]), new Float32Array([2, 0, 0, 0, 0, 1]), 2, 10);
    expect(hidden).toBe(0);
    const position = new Vector3();
    const rotation = new Quaternion();
    const scale = new Vector3();
    new Matrix4().fromArray(matrices, 0).decompose(position, rotation, scale);
    expect(position.toArray()).toEqual([1, 2, 3]);
    expect(scale.x).toBeCloseTo(10);
    const tip = new Vector3(0, 1, 0).applyQuaternion(rotation);
    expect(tip.x).toBeCloseTo(1);
    new Matrix4().fromArray(matrices, 16).decompose(position, rotation, scale);
    expect(scale.x).toBeCloseTo(5);
  });

  it("zero vectors are hidden", () => {
    const { matrices, hidden } = glyphMatrices(new Float32Array([0, 0, 0]), new Float32Array([0, 0, 0]), 1, 1);
    expect(hidden).toBe(1);
    expect(Array.from(matrices.slice(0, 3))).toEqual([0, 0, 0]);
  });

  it("segments are expanded with their colors", () => {
    const out = segmentArrays(new Float32Array([0, 0, 0, 1, 0, 0, 2, 0, 0]), new Uint32Array([0, 1, 1, 2]), new Float32Array([0, 0, 0, 0.5, 0.5, 0.5, 1, 1, 1]));
    expect(Array.from(out.positions)).toEqual([0, 0, 0, 1, 0, 0, 1, 0, 0, 2, 0, 0]);
    expect(Array.from(out.colors!.slice(6, 12))).toEqual([0.5, 0.5, 0.5, 1, 1, 1]);
  });

  it("volume box spans first to last grid point", () => {
    expect(volumeBox([5, 3, 2], [0.5, 1, 2], [-1, 0, 10])).toEqual({ center: [0, 1, 11], size: [2, 2, 2] });
  });

  it("flat volume keeps a tiny thickness", () => {
    expect(volumeBox([4, 4, 1], [1, 1, 1], [0, 0, 0]).size[2]).toBeGreaterThan(0);
  });

  it("glyph base length is 1/20 of the diagonal", () => {
    expect(glyphBaseLength([0, 3, 0, 4, 0, 0], 2)).toBeCloseTo(0.5);
    expect(glyphBaseLength(null, 3)).toBe(3);
  });
});
