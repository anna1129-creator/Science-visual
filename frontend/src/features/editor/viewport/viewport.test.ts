import { BufferGeometry, Group, Mesh, MeshBasicMaterial, Points, BoxGeometry } from "three";
import { describe, expect, it } from "vitest";
import type { DataBinding, Dataset, Derivation, Series, Variable } from "@/lib/api/types";
import { binding } from "../state/defaults";
import { visibleBounds, sameBounds } from "./bounds";
import { buildGeometry, expandCells } from "./buildGeometry";
import { axisRange, depthNear, fitDistance, gridCell, normalize, sectionPlane, sphereOfBounds, upVector, VIEW_PRESETS, viewDirection } from "./cameraViews";
import { colorRange, dataRange, effectiveComponent, resolveVariable } from "./colorRange";

const length = (v: number[]) => Math.hypot(...v);

describe("camera views", () => {
  it.each(VIEW_PRESETS.flatMap((p) => [[p, "y"], [p, "z"]] as const))("%s (%s up) is a unit vector", (preset, up) => {
    expect(length(viewDirection(preset, up))).toBeCloseTo(1, 12);
  });

  it("front looks along the depth axis", () => {
    expect(viewDirection("front", "y")).toEqual([0, 0, 1]);
    expect(viewDirection("front", "z")).toEqual([0, -1, 0]);
  });

  it("top looks down the up axis (almost exactly)", () => {
    expect(viewDirection("top", "y")[1]).toBeCloseTo(1, 6);
    expect(viewDirection("top", "z")[2]).toBeCloseTo(1, 6);
  });

  it("iso is the (1,1,1) direction", () => {
    const d = viewDirection("iso", "y");
    expect(d[0]).toBeCloseTo(d[1], 12);
    expect(d[1]).toBeCloseTo(d[2], 12);
  });

  it("up vector", () => {
    expect(upVector("y")).toEqual([0, 1, 0]);
    expect(upVector("z")).toEqual([0, 0, 1]);
  });

  it("normalize zero vector stays finite", () => {
    expect(normalize([0, 0, 0])).toEqual([0, 0, 0]);
  });

  it("depthNear follows the viewing distance but ignores small changes", () => {
    expect(depthNear(5000, 0.01)).toBe(5);
    expect(depthNear(6000, 5)).toBe(5);
    expect(depthNear(2, 5)).toBe(0.002);
  });

  it("fitDistance grows with radius and shrinks with fov", () => {
    expect(fitDistance(2, 50)).toBeCloseTo(2 * fitDistance(1, 50), 10);
    expect(fitDistance(1, 30)).toBeGreaterThan(fitDistance(1, 60));
    expect(fitDistance(1, 60, 1)).toBeCloseTo(2, 10);
  });

  it("sphereOfBounds", () => {
    const { center, radius } = sphereOfBounds([0, 2, 0, 2, 0, 2]);
    expect(center).toEqual([1, 1, 1]);
    expect(radius).toBeCloseTo(Math.sqrt(3), 12);
  });

  it("gridCell follows scene size", () => {
    expect(gridCell(null)).toBe(1);
    expect(gridCell(5)).toBe(1);
    expect(gridCell(500)).toBe(100);
    expect(gridCell(0.05)).toBe(0.01);
  });

  it("section keeps the low side unless flipped", () => {
    const keep = (axis: "x" | "y" | "z", pos: number, flip: boolean, p: [number, number, number]) => {
      const { normal, constant } = sectionPlane(axis, pos, flip);
      return normal[0] * p[0] + normal[1] * p[1] + normal[2] * p[2] + constant >= 0;
    };
    expect(keep("x", 1, false, [0.5, 0, 0])).toBe(true);
    expect(keep("x", 1, false, [1.5, 0, 0])).toBe(false);
    expect(keep("x", 1, true, [1.5, 0, 0])).toBe(true);
    expect(keep("z", -2, false, [0, 0, -3])).toBe(true);
    expect(keep("y", 0, true, [0, -1, 0])).toBe(false);
  });

  it("axisRange", () => {
    expect(axisRange([0, 1, 2, 5, 3, 3], "y")).toEqual([2, 5]);
    expect(axisRange([0, 1, 2, 5, 3, 3], "z")).toEqual([2, 4]);
    expect(axisRange(null, "x")).toEqual([-1, 1]);
  });
});

describe("geometry", () => {
  const positions = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0, 1, 1, 0]);
  const triangles = new Uint32Array([0, 1, 2, 1, 3, 2]);

  it("expandCells gives each triangle its own vertices and color", () => {
    const colors = new Float32Array([1, 0, 0, 0, 0, 1]);
    const out = expandCells(positions, triangles, colors);
    expect(out.positions.length).toBe(18);
    expect([...out.positions.slice(9, 12)]).toEqual([1, 0, 0]);
    expect([...out.colors.slice(0, 9)]).toEqual([1, 0, 0, 1, 0, 0, 1, 0, 0]);
    expect([...out.colors.slice(9, 18)]).toEqual([0, 0, 1, 0, 0, 1, 0, 0, 1]);
  });

  it("point colors keep the index", () => {
    const g = buildGeometry(positions, triangles, new Float32Array(12), "point");
    expect(g.getIndex()?.count).toBe(6);
    expect(g.getAttribute("color").count).toBe(4);
    expect(g.getAttribute("normal")).toBeDefined();
  });

  it("cell colors drop the index", () => {
    const g = buildGeometry(positions, triangles, new Float32Array(6), "cell");
    expect(g.getIndex()).toBeNull();
    expect(g.getAttribute("position").count).toBe(6);
  });

  it("points have no index or normals", () => {
    const g = buildGeometry(positions, null, null, null);
    expect(g.getIndex()).toBeNull();
    expect(g.getAttribute("normal")).toBeUndefined();
    expect(g.getAttribute("color")).toBeUndefined();
  });
});

describe("bounds", () => {
  it("skips hidden objects and helpers", () => {
    const root = new Group();
    const a = new Mesh(new BoxGeometry(2, 2, 2), new MeshBasicMaterial());
    const hidden = new Mesh(new BoxGeometry(100, 100, 100), new MeshBasicMaterial());
    hidden.visible = false;
    const helper = new Mesh(new BoxGeometry(50, 50, 50), new MeshBasicMaterial());
    helper.userData.helper = true;
    root.add(a, hidden, helper);
    expect(visibleBounds(root)).toEqual([-1, 1, -1, 1, -1, 1]);
  });

  it("applies transforms", () => {
    const root = new Group();
    const geometry = new BufferGeometry();
    geometry.setFromPoints([]);
    const points = new Points(new BoxGeometry(1, 1, 1));
    points.position.set(10, 0, 0);
    root.add(points);
    const bounds = visibleBounds(root)!;
    expect(bounds[0]).toBeCloseTo(9.5);
    expect(bounds[1]).toBeCloseTo(10.5);
  });

  it("empty scene has no bounds", () => {
    expect(visibleBounds(new Group())).toBeNull();
  });

  it("sameBounds", () => {
    expect(sameBounds(null, null)).toBe(true);
    expect(sameBounds([0, 1, 0, 1, 0, 1], null)).toBe(false);
    expect(sameBounds([0, 1, 0, 1, 0, 1], [0, 1, 0, 1, 0, 1 + 1e-12])).toBe(true);
    expect(sameBounds([0, 1, 0, 1, 0, 1], [0, 2, 0, 1, 0, 1])).toBe(false);
  });
});

describe("color range", () => {
  const scalar = { key: "point:p", name: "p", unit: "Pa", components: 1, min: [2], max: [8] } as unknown as Variable;
  const vector = { key: "point:U", name: "U", unit: null, components: 3, min: [0, -1, 5], max: [1, 1, 6], magnitude: { min: 5, max: 7 } } as unknown as Variable;
  const bind = (patch: Partial<DataBinding> = {}): DataBinding => ({ ...binding(1, "point:p", 1), ...patch });
  const shown = (key: string, index: number, components = 1) => ({ key, name: key.split(":")[1], association: "point", components, index });
  const dataset = {
    id: 1,
    meta: { variables: [scalar, vector] },
    display: { variables: [shown("point:p", 4), shown("point:U", 5, 3)] },
  } as unknown as Dataset;
  const resolved = (patch: Partial<DataBinding> = {}) => resolveVariable(bind(patch), dataset)!;

  it("effectiveComponent", () => {
    expect(effectiveComponent(1, bind({ component: 2 }))).toBeNull();
    expect(effectiveComponent(3, bind())).toBe("magnitude");
    expect(effectiveComponent(3, bind({ component: 1 }))).toBe(1);
    expect(effectiveComponent(3, bind({ component: 7 }))).toBe("magnitude");
  });

  it("dataRange uses full-data statistics", () => {
    expect(dataRange(scalar, null)).toEqual([2, 8]);
    expect(dataRange(vector, 1)).toEqual([-1, 1]);
    expect(dataRange(vector, "magnitude")).toEqual([5, 7]);
  });

  it("dataRange without values", () => {
    expect(dataRange({ components: 1, min: [null], max: [null] }, null)).toBeNull();
  });

  it("resolveVariable for a dataset", () => {
    const v = resolved();
    expect([v.displayIndex, v.unit, v.statsSource]).toEqual([4, "Pa", "dataset"]);
    expect(resolveVariable(bind({ variable: "point:q" }), dataset)).toBeNull();
    expect(resolveVariable(bind({ variable: null }), dataset)).toBeNull();
    expect(resolveVariable(bind(), undefined)).toBeNull();
  });

  it("colorRange prefers custom", () => {
    expect(colorRange(resolved({ range: { mode: "custom", min: 0, max: 100 } }), bind({ range: { mode: "custom", min: 0, max: 100 } }))).toEqual([0, 100]);
    expect(colorRange(resolved(), bind())).toEqual([2, 8]);
  });

  it("series uses the range over all time steps", () => {
    const series = { stats: { "point:p": { components: 1, min: [-10], max: [50] } } } as unknown as Series;
    const v = resolveVariable(bind(), dataset, null, series)!;
    expect(v.statsSource).toBe("series");
    expect(colorRange(v, bind())).toEqual([-10, 50]);
  });

  it("analysis prefers the source data range when the variable exists there", () => {
    const derivation = { display: { variables: [{ ...shown("point:p", 0), min: [3], max: [4] }] } } as unknown as Derivation;
    const v = resolveVariable(bind(), dataset, derivation)!;
    expect([v.displayIndex, v.statsSource]).toEqual([0, "dataset"]);
    expect(colorRange(v, bind())).toEqual([2, 8]);
  });

  it("analysis falls back to the computed range", () => {
    const derivation = { display: { variables: [{ ...shown("point:isovalue", 2), min: [0.5], max: [0.5] }] } } as unknown as Derivation;
    const v = resolveVariable(bind({ variable: "point:isovalue" }), dataset, derivation)!;
    expect(v.statsSource).toBe("derived");
    expect(v.unit).toBeNull();
    expect(colorRange(v, bind({ variable: "point:isovalue" }))).toEqual([0.5, 0.5]);
  });

  it("colorRange falls back to 0..1", () => {
    const empty = { key: "point:e", name: "e", unit: null, components: 1, min: [null], max: [null] } as unknown as Variable;
    const d = { meta: { variables: [empty] }, display: { variables: [shown("point:e", 0)] } } as unknown as Dataset;
    expect(colorRange(resolveVariable(bind({ variable: "point:e" }), d)!, bind())).toEqual([0, 1]);
  });
});
