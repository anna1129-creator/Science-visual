import { describe, expect, it } from "vitest";
import type { Dataset, Graph, GraphNode, Scene, Variable } from "@/lib/api/types";
import { applyPlan, STYLES } from "../assistant/applyPlan";
import { matchQuantity, presetActions } from "../presets/builtin";
import { emptyScene } from "../state/defaults";
import { describe as describeChanges, diffScenes, categorize, mainCategory, mergeKey, nextHistory } from "../state/history";
import { addObject, updateObject } from "../state/sceneOps";
import { datasetObject } from "../state/defaults";
import { canConnect, compileGraph, syncScene, upstream, variablesAfter } from "./compile";
import { compatible, NODE_SPECS, PALETTE } from "./nodeTypes";

const v = (key: string, components = 1): Variable =>
  ({
    key,
    name: key.split(":")[1],
    association: key.split(":")[0],
    unit: null,
    components,
    min: Array(components).fill(0),
    max: Array(components).fill(10),
    ...(components > 1 ? { magnitude: { min: 0, max: 5 } } : {}),
  }) as unknown as Variable;

function dataset(extra: Partial<Dataset> & { vtk_type?: string; variables?: Variable[] } = {}): Dataset {
  const { vtk_type = "UnstructuredGrid", variables = [v("point:p"), v("point:U", 3), v("cell:id")], ...rest } = extra;
  return {
    id: 1,
    filename: "flow.vtu",
    format: "vtu",
    status: "ready",
    meta: { vtk_type, bounds: [0, 2, 0, 2, 0, 2], variables, coordinates: { columns: null }, time: null },
    display: { kind: "mesh", variables: [] },
    ...rest,
  } as unknown as Dataset;
}

const node = (id: string, type: GraphNode["type"], params: Record<string, unknown> = {}): GraphNode => ({
  id,
  type,
  name: id,
  position: [0, 0],
  parent_id: null,
  params: { ...NODE_SPECS[type].defaults, ...params },
});
const edge = (source: string, target: string, target_handle = "in") => ({
  id: `${source}-${target}-${target_handle}`,
  source,
  source_handle: "out",
  target,
  target_handle,
});

/** 데이터 → Threshold → 계산기 → 등값면 → 장면 */
function chain(): Graph {
  return {
    nodes: [
      node("d", "dataset", { dataset_id: 1 }),
      node("t", "threshold", { variable: "point:p", lower: 2, upper: 8 }),
      node("c", "calculator", { name: "g", expression: "p * 2" }),
      node("iso", "contour", { variable: "point:g", values: [5] }),
      node("o", "scene_output"),
    ],
    edges: [edge("d", "t"), edge("t", "c"), edge("c", "iso"), edge("iso", "o")],
  };
}

describe("node specs", () => {
  it("every runnable node type has a spec", () => {
    const runnable = PALETTE.flatMap((g) => g.items).filter((i) => i.available).map((i) => i.type);
    for (const type of runnable) expect(NODE_SPECS[type as GraphNode["type"]]).toBeDefined();
  });

  it("not-yet-built nodes are marked with a phase or as planned", () => {
    const later = PALETTE.flatMap((g) => g.items).filter((i) => !i.available);
    expect(later.map((i) => i.type)).toContain("video_render");
    expect(later.every((i) => i.phase === null || i.phase >= 4)).toBe(true);
  });

  it("port kinds must match", () => {
    expect(compatible("dataset", "out", "threshold", "in")).toBe(true);
    expect(compatible("parameter", "out", "threshold", "lower")).toBe(true);
    expect(compatible("parameter", "out", "threshold", "in")).toBe(false);
    expect(compatible("surface", "out", "scene_output", "in")).toBe(true);
    expect(compatible("dataset", "out", "scene_output", "in")).toBe(false);
  });
});

describe("variablesAfter (same rules as the server)", () => {
  it("calculator adds, resample turns everything into point data on an image", () => {
    const d = dataset();
    const state = variablesAfter(d, [{ op: "calculator", name: "g", association: "cell", expression: "id" }, { op: "resample", dimensions: [4, 4, 4] }]);
    expect(Object.keys(state.vars).sort()).toEqual(["point:U", "point:g", "point:id", "point:p"]);
    expect(state.image).toBe(true);
  });

  it("threshold makes it unstructured, cell_to_point adds point copies", () => {
    const state = variablesAfter(dataset({ vtk_type: "ImageData" }), [{ op: "threshold", variable: "point:p", component: null, lower: 0, upper: 1 }, { op: "cell_to_point" }]);
    expect(state.image).toBe(false);
    expect(state.vars["point:id"]).toBe(1);
  });
});

describe("compileGraph", () => {
  it("turns a chain into one analysis with a pipeline", () => {
    const { outputs, problems } = compileGraph(chain(), [dataset()]);
    expect(problems).toEqual({});
    expect(outputs).toHaveLength(1);
    expect(outputs[0].params).toEqual({
      kind: "contour",
      variable: "point:g",
      component: null,
      values: [5],
      pipeline: [
        { op: "threshold", variable: "point:p", component: null, lower: 2, upper: 8 },
        { op: "calculator", name: "g", association: "point", expression: "p * 2" },
      ],
    });
  });

  it("parameter nodes feed numeric inputs", () => {
    const graph = chain();
    graph.nodes.push(node("k", "parameter", { value: 3.5 }));
    graph.edges.push(edge("k", "t", "lower"), edge("k", "iso", "value"));
    const params = compileGraph(graph, [dataset()]).outputs[0].params as { values: number[]; pipeline: { lower?: number }[] };
    expect(params.values).toEqual([3.5]);
    expect(params.pipeline[0].lower).toBe(3.5);
  });

  it("reports a missing input on the node", () => {
    const graph = chain();
    graph.edges = graph.edges.filter((e) => e.source !== "t");
    const { outputs, problems } = compileGraph(graph, [dataset()]);
    expect(outputs).toEqual([]);
    expect(problems.iso.key).toBe("graph.problem.missingInput");
  });

  it("reports a dataset that is not chosen or not VTK", () => {
    const graph = chain();
    graph.nodes[0].params.dataset_id = 9;
    expect(compileGraph(graph, [dataset()]).problems.d.key).toBe("graph.problem.noDataset");
    graph.nodes[0].params.dataset_id = 1;
    expect(compileGraph(graph, [dataset({ format: "csv" })]).problems.d.key).toBe("graph.problem.datasetNotVtk");
  });

  it("visualizations without a scene output are flagged", () => {
    const graph = chain();
    graph.nodes = graph.nodes.filter((n) => n.id !== "o");
    graph.edges = graph.edges.filter((e) => e.target !== "o");
    expect(compileGraph(graph, [dataset()]).problems.iso.key).toBe("graph.problem.noOutput");
  });

  it("invalid params are caught before reaching the server", () => {
    const graph = chain();
    graph.nodes[1].params.lower = 9;
    expect(compileGraph(graph, [dataset()]).problems.iso.key).toBe("analysis.problem.range");
  });

  it("upstream walks back to the dataset", () => {
    const { dataset: source, chain: steps } = upstream(chain(), "iso");
    expect(source?.id).toBe("d");
    expect(steps.map((n) => n.id)).toEqual(["t", "c"]);
  });

  it("defaults fill empty viz params from the data", () => {
    const graph: Graph = { nodes: [node("d", "dataset", { dataset_id: 1 }), node("s", "streamlines"), node("o", "scene_output")], edges: [edge("d", "s"), edge("s", "o")] };
    const params = compileGraph(graph, [dataset()]).outputs[0].params as { vector: string; seed: { kind: string } };
    expect(params.vector).toBe("point:U");
    expect(params.seed.kind).toBe("sphere");
  });
});

describe("syncScene", () => {
  it("creates, then updates in place keeping display settings, then removes", () => {
    const graph = chain();
    const datasets = [dataset()];
    let scene = syncScene(emptyScene(), compileGraph(graph, datasets), datasets, graph);
    expect(scene.objects).toHaveLength(1);
    const created = scene.objects[0];
    expect(created.source_node).toBe("iso");
    scene = updateObject(scene, created.id, { data: { ...created.data!, color_map: "plasma" } });
    graph.nodes[3].params.values = [6];
    scene = syncScene(scene, compileGraph(graph, datasets), datasets, graph);
    expect(scene.objects).toHaveLength(1);
    expect(scene.objects[0].id).toBe(created.id);
    expect(scene.objects[0].data?.color_map).toBe("plasma");
    expect((scene.objects[0].analysis?.params as { values: number[] }).values).toEqual([6]);
    const without = { ...graph, nodes: graph.nodes.filter((n) => n.id !== "iso") };
    scene = syncScene(scene, compileGraph(without, datasets), datasets, without);
    expect(scene.objects).toHaveLength(0);
  });

  it("leaves hand-made objects alone", () => {
    const datasets = [dataset()];
    const own = addObject(emptyScene(), datasetObject(datasets[0]));
    const scene = syncScene(own, { outputs: [], problems: {} }, datasets, chain());
    expect(scene.objects).toHaveLength(1);
  });
});

describe("canConnect", () => {
  const base: Graph = { nodes: [node("d", "dataset"), node("t", "threshold"), node("s", "surface"), node("o", "scene_output"), node("k", "parameter")], edges: [edge("d", "t")] };

  it("allows a matching new link", () => {
    expect(canConnect(base, { source: "t", source_handle: "out", target: "s", target_handle: "in" })).toBe(true);
  });

  it("rejects wrong kinds, a second input and cycles", () => {
    expect(canConnect(base, { source: "k", source_handle: "out", target: "t", target_handle: "in" })).toBe(false);
    expect(canConnect(base, { source: "d", source_handle: "out", target: "t", target_handle: "in" })).toBe(false);
    const looped: Graph = { ...base, nodes: [...base.nodes, node("t2", "threshold")], edges: [edge("t", "t2")] };
    expect(canConnect(looped, { source: "t2", source_handle: "out", target: "t", target_handle: "in" })).toBe(false);
  });
});

describe("history", () => {
  const datasets = [dataset()];
  const one = addObject(emptyScene(), datasetObject(datasets[0]));
  const id = one.objects[0].id;

  it("classifies computation, visual, structure, view", () => {
    expect(categorize("object", "analysis.params.values")).toBe("computation");
    expect(categorize("object", "data.color_map")).toBe("visual");
    expect(categorize("object", "data.dataset_id")).toBe("computation");
    expect(categorize("object", "name")).toBe("structure");
    expect(categorize("view", "background")).toBe("view");
    expect(categorize("graph", "nodes")).toBe("computation");
  });

  it("diff lists added objects and changed fields", () => {
    expect(diffScenes(emptyScene(), one)[0]).toMatchObject({ kind: "added", objectId: id });
    const recolored = updateObject(one, id, { data: { ...one.objects[0].data!, color_map: "plasma" } });
    const changes = diffScenes(one, recolored);
    expect(changes).toHaveLength(1);
    expect(changes[0]).toMatchObject({ path: "data.color_map", before: "viridis", after: "plasma", category: "visual" });
    expect(mainCategory(changes)).toBe("visual");
    expect(describeChanges(changes).key).toBe("history.changed");
  });

  it("graph layout moves are not counted as computation", () => {
    const withGraph: Scene = { ...emptyScene(), graph: chain() };
    const moved: Scene = { ...withGraph, graph: { ...withGraph.graph, nodes: withGraph.graph.nodes.map((n) => (n.id === "d" ? { ...n, position: [50, 60] } : n)) } };
    expect(mainCategory(diffScenes(withGraph, moved))).toBe("view");
  });

  it("camera-only changes are not recorded", () => {
    const moved = { ...one, camera: { position: [1, 2, 3], target: [0, 0, 0], fov: 50 } as Scene["camera"] };
    expect(nextHistory([], one, moved, 0)).toEqual([]);
  });

  it("rapid edits of the same field merge into one entry", () => {
    const a = updateObject(one, id, { opacity: 0.9 });
    const b = updateObject(a, id, { opacity: 0.8 });
    let past = nextHistory([], one, a, 1000);
    past = nextHistory(past, a, b, 1300);
    expect(past).toHaveLength(1);
    expect(past[0].scene).toBe(one);
    past = nextHistory(past, b, updateObject(b, id, { opacity: 0.7 }), 3000);
    expect(past).toHaveLength(2);
  });

  it("merge keys differ for different fields", () => {
    const a = diffScenes(one, updateObject(one, id, { opacity: 0.5 }));
    const b = diffScenes(one, updateObject(one, id, { wireframe: true }));
    expect(mergeKey(a)).not.toBe(mergeKey(b));
  });
});

describe("assistant plan and presets", () => {
  const name = (kind: string, file: string) => `${kind} · ${file}`;

  it("applyPlan adds, recolors, styles and passes cameras and outliers through", () => {
    const datasets = [dataset()];
    const applied = applyPlan(
      emptyScene(),
      [
        { type: "add_dataset", dataset_id: 1, variable: "point:p", component: null, color_map: "coolwarm" },
        { type: "style", name: "paper" },
        { type: "camera", preset: "front" },
        { type: "outliers", dataset_id: 1, variable: "point:p", component: "magnitude" },
        { type: "add_dataset", dataset_id: 99, variable: null, component: null, color_map: null },
      ],
      datasets,
      name,
    );
    expect(applied.scene.objects[0].data).toMatchObject({ variable: "point:p", color_map: "coolwarm" });
    expect(applied.scene.view).toMatchObject(STYLES.paper);
    expect(applied.cameras).toEqual(["front"]);
    expect(applied.outliers).toHaveLength(1);
    expect(applied.skipped).toHaveLength(1);
  });

  it("set_display resets the range when the variable changes", () => {
    const datasets = [dataset()];
    const scene = addObject(emptyScene(), datasetObject(datasets[0]));
    const id = scene.objects[0].id;
    const custom = updateObject(scene, id, { data: { ...scene.objects[0].data!, range: { mode: "custom", min: 0, max: 1 } } });
    const applied = applyPlan(custom, [{ type: "set_display", object_id: id, variable: "point:U", component: "magnitude", color_map: null }], datasets, name);
    expect(applied.scene.objects[0].data?.range.mode).toBe("auto");
  });

  it("matchQuantity uses names only and skips the time column", () => {
    const d = dataset({ variables: [v("point:T"), v("point:p"), v("point:U", 3), v("point:t")] });
    d.meta!.time = { column: "t" } as never;
    expect(matchQuantity(d, "temperature")?.key).toBe("point:T");
    expect(matchQuantity(d, "pressure")?.key).toBe("point:p");
    expect(matchQuantity(d, "velocity")?.key).toBe("point:U");
    expect(matchQuantity(dataset({ variables: [v("point:f")] }), "pressure")).toBeNull();
  });

  it("presetActions explain why a preset cannot be used", () => {
    expect(presetActions("volume", dataset(), emptyScene(), null).problem).toBe("presets.problem.needsImage");
    expect(presetActions("streamlines", dataset({ format: "csv" }), emptyScene(), null).problem).toBe("presets.problem.needsVtk");
    expect(presetActions("pressure", dataset({ variables: [v("point:f")] }), emptyScene(), null).problem).toBe("presets.problem.noMatch");
  });

  it("presetActions targets the object already showing the data", () => {
    const d = dataset();
    const scene = addObject(emptyScene(), datasetObject(d));
    const { actions } = presetActions("pressure", d, scene, null);
    expect(actions[0]).toMatchObject({ type: "set_display", object_id: scene.objects[0].id, color_map: "coolwarm" });
    expect(presetActions("streamlines", d, scene, null).actions[0].type).toBe("add_analysis");
  });
});
