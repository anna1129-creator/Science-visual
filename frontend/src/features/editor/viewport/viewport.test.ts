import { BufferGeometry, Group, Mesh, MeshBasicMaterial, Points, BoxGeometry } from "three";
import { describe, expect, it } from "vitest";
import type { DataBinding, Dataset, Variable } from "@/lib/api/types";
import { visibleBounds, sameBounds } from "./bounds";
import { buildGeometry, expandCells } from "./buildGeometry";
import { axisRange, fitDistance, gridCell, normalize, sectionPlane, sphereOfBounds, upVector, VIEW_PRESETS, viewDirection } from "./cameraViews";
import { boundVariable, colorRange, dataRange, effectiveComponent } from "./colorRange";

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
  const scalar = { key: "point:p", name: "p", components: 1, min: [2], max: [8] } as unknown as Variable;
  const vector = { key: "point:U", name: "U", components: 3, min: [0, -1, 5], max: [1, 1, 6], magnitude: { min: 5, max: 7 } } as unknown as Variable;
  const bind = (patch: Partial<DataBinding> = {}): DataBinding => ({
    dataset_id: 1,
    variable: "point:p",
    component: null,
    color_map: "viridis",
    range: { mode: "auto", min: null, max: null },
    point_size: 2,
    ...patch,
  });

  it("effectiveComponent", () => {
    expect(effectiveComponent(scalar, bind({ component: 2 }))).toBeNull();
    expect(effectiveComponent(vector, bind())).toBe("magnitude");
    expect(effectiveComponent(vector, bind({ component: 1 }))).toBe(1);
    expect(effectiveComponent(vector, bind({ component: 7 }))).toBe("magnitude");
  });

  it("dataRange uses full-data statistics", () => {
    expect(dataRange(scalar, null)).toEqual([2, 8]);
    expect(dataRange(vector, 1)).toEqual([-1, 1]);
    expect(dataRange(vector, "magnitude")).toEqual([5, 7]);
  });

  it("dataRange without values", () => {
    const empty = { components: 1, min: [null], max: [null] } as unknown as Variable;
    expect(dataRange(empty, null)).toBeNull();
  });

  it("colorRange prefers custom", () => {
    expect(colorRange(scalar, bind({ range: { mode: "custom", min: 0, max: 100 } }))).toEqual([0, 100]);
    expect(colorRange(scalar, bind())).toEqual([2, 8]);
  });

  it("colorRange falls back to 0..1", () => {
    const empty = { components: 1, min: [null], max: [null] } as unknown as Variable;
    expect(colorRange(empty, bind())).toEqual([0, 1]);
  });

  it("boundVariable needs both meta and display", () => {
    const dataset = {
      meta: { variables: [scalar] },
      display: { variables: [{ key: "point:p", name: "p", association: "point", components: 1, index: 4 }] },
    } as unknown as Dataset;
    expect(boundVariable(dataset, bind())?.display.index).toBe(4);
    expect(boundVariable(dataset, bind({ variable: "point:q" }))).toBeNull();
    expect(boundVariable(dataset, bind({ variable: null }))).toBeNull();
    expect(boundVariable(undefined, bind())).toBeNull();
  });
});
