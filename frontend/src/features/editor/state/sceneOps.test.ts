import { describe, expect, it } from "vitest";
import type { Dataset, Scene } from "@/lib/api/types";
import { baseObject, datasetObject, emptyScene, geometryObject, groupObject, lightObject, newId } from "./defaults";
import {
  addObject,
  descendantIds,
  duplicateObject,
  findObject,
  groupObjects,
  inherited,
  moveObject,
  removeObject,
  renameObject,
  ungroup,
  updateObject,
  usesDataset,
} from "./sceneOps";
import { flattenTree } from "./tree";

/** a(그룹) > [b, c(그룹) > [d]], e */
function sample(): Scene {
  let scene = emptyScene();
  const make = (id: string, type: "group" | "geometry", parent: string | null) => {
    const obj = type === "group" ? groupObject(id) : geometryObject("box", id);
    scene = addObject(scene, { ...obj, id }, parent);
  };
  make("a", "group", null);
  make("b", "geometry", "a");
  make("c", "group", "a");
  make("d", "geometry", "c");
  make("e", "geometry", null);
  return scene;
}

const ids = (scene: Scene) => scene.objects.map((o) => o.id);

describe("ids and defaults", () => {
  it("newId matches the server pattern", () => {
    for (let i = 0; i < 50; i += 1) expect(newId()).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
  });

  it("newId is unique", () => {
    expect(new Set(Array.from({ length: 200 }, newId)).size).toBe(200);
  });

  it("emptyScene matches the server defaults", () => {
    expect(emptyScene()).toEqual({
      version: 1,
      objects: [],
      view: { grid: true, axes: true, up_axis: "y", background: "#0d1117", look: null },
      section: { enabled: false, axis: "x", position: 0, flip: false },
      camera: null,
      graph: { nodes: [], edges: [] },
      animation: {
        duration: 10,
        fps: 30,
        interpolation: "smooth",
        camera: [],
        tracks: [],
        data_time: { enabled: false, steps_per_second: 1, start_step: 0, loop: false },
        particles: [],
        captions: [],
        effects: { scale_bar: false, fade_cuts: false, fade_seconds: 0.5, dust: false, dust_count: 120, light_sweep: false, sweep_degrees: 40 },
        cuts: [],
      },
      publication: { venue: null, custom: null, approvals: [] },
    });
  });

  it("objects carry only their own part", () => {
    expect(geometryObject("sphere", "s").shape?.kind).toBe("sphere");
    expect(lightObject("ambient", "l").light?.kind).toBe("ambient");
    expect(groupObject("g").shape).toBeNull();
    expect(baseObject("group", "g").data).toBeNull();
  });

  it("datasetObject colors by the first scalar", () => {
    const dataset = {
      id: 7,
      filename: "flow.vtu",
      display: {
        variables: [
          { key: "point:U", name: "U", association: "point", components: 3, index: 0 },
          { key: "point:p", name: "p", association: "point", components: 1, index: 1 },
        ],
      },
    } as unknown as Dataset;
    const obj = datasetObject(dataset);
    expect(obj.name).toBe("flow.vtu");
    expect(obj.data).toMatchObject({ dataset_id: 7, variable: "point:p", component: null, color_map: "viridis" });
  });

  it("datasetObject uses magnitude when only vectors exist", () => {
    const dataset = {
      id: 1,
      filename: "u.vtp",
      display: { variables: [{ key: "point:U", name: "U", association: "point", components: 3, index: 0 }] },
    } as unknown as Dataset;
    expect(datasetObject(dataset).data?.component).toBe("magnitude");
  });

  it("datasetObject skips CSV coordinate columns", () => {
    const variable = (name: string, index: number) => ({ key: `point:${name}`, name, association: "point", components: 1, index });
    const dataset = {
      id: 2,
      filename: "plate.csv",
      meta: { coordinates: { columns: { x: "x", y: "y", z: "z" } } },
      display: { variables: [variable("x", 0), variable("y", 1), variable("z", 2), variable("temperature", 3)] },
    } as unknown as Dataset;
    expect(datasetObject(dataset).data?.variable).toBe("point:temperature");
  });

  it("datasetObject skips the time column too", () => {
    const variable = (name: string, index: number) => ({ key: `point:${name}`, name, association: "point", components: 1, index });
    const dataset = {
      id: 2,
      filename: "plate_time.csv",
      meta: { coordinates: { columns: { x: "x", y: "y", z: "z" } }, time: { column: "time" } },
      display: { variables: [variable("x", 0), variable("time", 1), variable("temperature", 2)] },
    } as unknown as Dataset;
    expect(datasetObject(dataset).data?.variable).toBe("point:temperature");
  });

  it("datasetObject falls back to a coordinate when nothing else exists", () => {
    const dataset = {
      id: 2,
      filename: "xyz.csv",
      meta: { coordinates: { columns: { x: "x", y: "y", z: null } } },
      display: { variables: [{ key: "point:x", name: "x", association: "point", components: 1, index: 0 }] },
    } as unknown as Dataset;
    expect(datasetObject(dataset).data?.variable).toBe("point:x");
  });

  it("datasetObject without variables is solid color", () => {
    const dataset = { id: 1, filename: "x.vtp", display: { variables: [] } } as unknown as Dataset;
    expect(datasetObject(dataset).data?.variable).toBeNull();
  });
});

describe("tree helpers", () => {
  it("descendantIds", () => {
    expect([...descendantIds(sample(), "a")].sort()).toEqual(["a", "b", "c", "d"]);
    expect([...descendantIds(sample(), "e")]).toEqual(["e"]);
  });

  it("inherited hidden and locked", () => {
    let scene = updateObject(sample(), "a", { visible: false });
    expect(inherited(scene, "d", "hidden")).toBe(true);
    expect(inherited(scene, "e", "hidden")).toBe(false);
    scene = updateObject(scene, "c", { locked: true });
    expect(inherited(scene, "d", "locked")).toBe(true);
    expect(inherited(scene, "b", "locked")).toBe(false);
  });

  it("flattenTree keeps order and depth", () => {
    const rows = flattenTree(sample());
    expect(rows.map((r) => [r.object.id, r.depth, r.hasChildren])).toEqual([
      ["a", 0, true],
      ["b", 1, false],
      ["c", 1, true],
      ["d", 2, false],
      ["e", 0, false],
    ]);
  });

  it("flattenTree hides collapsed children", () => {
    expect(flattenTree(sample(), new Set(["c"])).map((r) => r.object.id)).toEqual(["a", "b", "c", "e"]);
    expect(flattenTree(sample(), new Set(["a"])).map((r) => r.object.id)).toEqual(["a", "e"]);
  });
});

describe("edits", () => {
  it("addObject sets parent", () => {
    const scene = addObject(emptyScene(), { ...groupObject("g"), id: "g" }, "x");
    expect(scene.objects[0].parent_id).toBe("x");
  });

  it("updateObject never changes id", () => {
    const scene = updateObject(sample(), "b", { id: "zzz", name: "B" } as never);
    expect(findObject(scene, "b")?.name).toBe("B");
  });

  it("rename trims and ignores blank", () => {
    expect(findObject(renameObject(sample(), "b", "  Probe  "), "b")?.name).toBe("Probe");
    const same = sample();
    expect(renameObject(same, "b", "   ")).toBe(same);
    expect(findObject(renameObject(sample(), "b", "x".repeat(200)), "b")?.name).toHaveLength(120);
  });

  it("removeObject removes the subtree", () => {
    expect(ids(removeObject(sample(), "a"))).toEqual(["e"]);
    expect(ids(removeObject(sample(), "c"))).toEqual(["a", "b", "e"]);
  });

  it("duplicateObject copies a subtree with new ids right after it", () => {
    const { scene, newId: copyId } = duplicateObject(sample(), "c", " copy");
    expect(copyId).not.toBeNull();
    const order = ids(scene);
    expect(order.slice(0, 4)).toEqual(["a", "b", "c", "d"]);
    const copy = findObject(scene, copyId)!;
    expect(copy.name).toBe("c copy");
    expect(copy.parent_id).toBe("a");
    const child = scene.objects[5];
    expect(child.parent_id).toBe(copyId);
    expect(child.name).toBe("d");
    expect(order[6]).toBe("e");
    expect(new Set(order).size).toBe(order.length);
  });

  it("duplicate is deep (changing the copy leaves the original)", () => {
    const { scene, newId: copyId } = duplicateObject(sample(), "b", " copy");
    const changed = updateObject(scene, copyId!, { transform: { position: [9, 9, 9], rotation: [0, 0, 0], scale: [1, 1, 1] } });
    expect(findObject(changed, "b")?.transform.position).toEqual([0, 0, 0]);
  });

  it("duplicate of unknown id does nothing", () => {
    const scene = sample();
    expect(duplicateObject(scene, "nope", " copy")).toEqual({ scene, newId: null });
  });

  it("groupObjects puts the group where the first object was", () => {
    const group = { ...groupObject("G"), id: "G" };
    const scene = groupObjects(sample(), ["e"], group);
    expect(findObject(scene, "e")?.parent_id).toBe("G");
    expect(findObject(scene, "G")?.parent_id).toBeNull();
    expect(ids(scene).indexOf("G")).toBe(ids(scene).indexOf("e") - 1);
  });

  it("groupObjects with nothing chosen is a no-op", () => {
    const scene = sample();
    expect(groupObjects(scene, [], { ...groupObject("G"), id: "G" })).toBe(scene);
  });

  it("ungroup lifts children to the parent", () => {
    const scene = ungroup(sample(), "c");
    expect(findObject(scene, "c")).toBeUndefined();
    expect(findObject(scene, "d")?.parent_id).toBe("a");
  });

  it("ungroup ignores non-groups", () => {
    const scene = sample();
    expect(ungroup(scene, "b")).toBe(scene);
  });
});

describe("moveObject", () => {
  it("before another object", () => {
    const scene = moveObject(sample(), "e", "a", "before");
    expect(ids(scene)[0]).toBe("e");
    expect(findObject(scene, "e")?.parent_id).toBeNull();
  });

  it("after a group goes after its whole subtree", () => {
    const scene = moveObject(sample(), "b", "c", "after");
    expect(ids(scene)).toEqual(["a", "c", "d", "b", "e"]);
    expect(findObject(scene, "b")?.parent_id).toBe("a");
  });

  it("inside a group", () => {
    const scene = moveObject(sample(), "e", "c", "inside");
    expect(findObject(scene, "e")?.parent_id).toBe("c");
  });

  it("moves the subtree with it", () => {
    const scene = moveObject(sample(), "c", "e", "after");
    expect(ids(scene)).toEqual(["a", "b", "e", "c", "d"]);
    expect(findObject(scene, "c")?.parent_id).toBeNull();
    expect(findObject(scene, "d")?.parent_id).toBe("c");
  });

  it("cannot move into its own subtree", () => {
    const scene = sample();
    expect(moveObject(scene, "a", "d", "before")).toBe(scene);
    expect(moveObject(scene, "a", "c", "inside")).toBe(scene);
  });

  it("cannot drop inside a non-group", () => {
    const scene = sample();
    expect(moveObject(scene, "e", "b", "inside")).toBe(scene);
  });

  it("dropping on itself does nothing", () => {
    const scene = sample();
    expect(moveObject(scene, "b", "b", "after")).toBe(scene);
  });

  it("keeps every object exactly once", () => {
    const scene = moveObject(moveObject(sample(), "d", "e", "after"), "b", "d", "before");
    expect(ids(scene).sort()).toEqual(["a", "b", "c", "d", "e"]);
  });
});

describe("usesDataset", () => {
  it("finds dataset objects", () => {
    const dataset = { id: 3, filename: "a.csv", display: { variables: [] } } as unknown as Dataset;
    const scene = addObject(emptyScene(), datasetObject(dataset));
    expect(usesDataset(scene, 3)).toBe(true);
    expect(usesDataset(scene, 4)).toBe(false);
  });
});
