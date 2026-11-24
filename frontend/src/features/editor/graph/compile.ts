import type { AnalysisParams, Dataset, Graph, GraphEdge, GraphNode, ProcessingStep, Scene, SceneObject, Vec3 } from "@/lib/api/types";
import { checkParams } from "../analysis/checkParams";
import { boundsCenter, diagonal } from "../analysis/analysisDefaults";
import { analysisObject } from "../state/defaults";
import { compatible, NODE_SPECS } from "./nodeTypes";

export interface NodeProblem {
  key: string;
  params: Record<string, unknown>;
}

export interface CompiledOutput {
  nodeId: string;
  name: string;
  datasetId: number;
  params: AnalysisParams;
  color: string | null;
}

export interface Compiled {
  outputs: CompiledOutput[];
  problems: Record<string, NodeProblem>;
}

export interface VariableState {
  vars: Record<string, number>;
  image: boolean;
}

const PROCESSING = new Set(["threshold", "calculator", "resample", "cell_to_point"]);
const VISUAL = new Set(["surface", "volume", "streamlines", "glyphs", "contour", "slice"]);

/** 처리 단계를 거친 뒤 쓸 수 있는 변수(서버 checks.walk_pipeline 과 같은 규칙). */
export function variablesAfter(dataset: Dataset, pipeline: ProcessingStep[]): VariableState {
  const state: VariableState = {
    vars: Object.fromEntries((dataset.meta?.variables ?? []).map((v) => [v.key, v.components])),
    image: dataset.meta?.vtk_type === "ImageData",
  };
  for (const step of pipeline) {
    if (step.op === "threshold") state.image = false;
    else if (step.op === "calculator") state.vars[`${step.association}:${step.name}`] = 1;
    else if (step.op === "resample") {
      const merged: Record<string, number> = {};
      for (const [key, count] of Object.entries(state.vars)) {
        const point = `point:${key.split(":").slice(1).join(":")}`;
        if (!(point in merged)) merged[point] = count;
      }
      state.vars = merged;
      state.image = true;
    } else if (step.op === "cell_to_point") {
      for (const [key, count] of Object.entries(state.vars)) {
        if (key.startsWith("cell:")) {
          const point = `point:${key.slice(5)}`;
          if (!(point in state.vars)) state.vars[point] = count;
        }
      }
    }
  }
  return state;
}

function incoming(graph: Graph, nodeId: string, handle: string): GraphEdge | undefined {
  return graph.edges.find((e) => e.target === nodeId && e.target_handle === handle);
}

/** 숫자 입력에 값 노드가 이어져 있으면 그 값. */
function numberInput(graph: Graph, byId: Map<string, GraphNode>, nodeId: string, handle: string): number | null {
  const edge = incoming(graph, nodeId, handle);
  const source = edge ? byId.get(edge.source) : undefined;
  const value = source?.type === "parameter" ? Number(source.params.value) : null;
  return value !== null && Number.isFinite(value) ? value : null;
}

/** 시각화 노드에서 거꾸로 올라가 데이터 노드와 처리 단계를 찾는다. */
export function upstream(graph: Graph, nodeId: string): { dataset: GraphNode | null; chain: GraphNode[]; problem: NodeProblem | null } {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const chain: GraphNode[] = [];
  let current = byId.get(nodeId);
  const seen = new Set<string>();
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    const edge = incoming(graph, current.id, "in");
    if (!edge) return { dataset: null, chain, problem: { key: "graph.problem.missingInput", params: { node: current.name } } };
    const source = byId.get(edge.source);
    if (!source) return { dataset: null, chain, problem: { key: "graph.problem.missingInput", params: { node: current.name } } };
    if (source.type === "dataset") return { dataset: source, chain: chain.reverse(), problem: null };
    if (!PROCESSING.has(source.type)) return { dataset: null, chain, problem: { key: "graph.problem.wrongInput", params: { node: current.name } } };
    chain.push(source);
    current = source;
  }
  return { dataset: null, chain, problem: { key: "graph.problem.missingInput", params: { node: nodeId } } };
}

/** 처리 노드 → 처리 단계. */
export function toStep(graph: Graph, byId: Map<string, GraphNode>, node: GraphNode): ProcessingStep {
  const p = node.params;
  switch (node.type) {
    case "threshold":
      return {
        op: "threshold",
        variable: String(p.variable ?? ""),
        component: (p.component ?? null) as ProcessingStep extends { component: infer C } ? C : never,
        lower: numberInput(graph, byId, node.id, "lower") ?? Number(p.lower),
        upper: numberInput(graph, byId, node.id, "upper") ?? Number(p.upper),
      } as ProcessingStep;
    case "calculator":
      return { op: "calculator", name: String(p.name ?? ""), association: p.association === "cell" ? "cell" : "point", expression: String(p.expression ?? "") };
    case "resample":
      return { op: "resample", dimensions: (p.dimensions as Vec3) ?? [32, 32, 32] };
    default:
      return { op: "cell_to_point" };
  }
}

/** 시각화 노드 → 계산 설정(처리 단계 포함). 값이 비었으면 데이터에서 기본값. */
export function toParams(graph: Graph, byId: Map<string, GraphNode>, node: GraphNode, dataset: Dataset, pipeline: ProcessingStep[]): AnalysisParams {
  const p = node.params;
  const center = boundsCenter(dataset.meta?.bounds);
  const vars = variablesAfter(dataset, pipeline).vars;
  const firstScalar = (pointOnly: boolean) => Object.keys(vars).find((k) => (!pointOnly || k.startsWith("point:")) && vars[k] === 1) ?? Object.keys(vars)[0] ?? "";
  const firstVector = (pointOnly: boolean) => Object.keys(vars).find((k) => (!pointOnly || k.startsWith("point:")) && vars[k] === 3) ?? "";
  const component = (p.component ?? null) as number | "magnitude" | null;
  switch (node.type) {
    case "contour": {
      const wired = numberInput(graph, byId, node.id, "value");
      const values = wired !== null ? [wired] : ((p.values as number[]) ?? []);
      return { kind: "contour", variable: String(p.variable ?? firstScalar(true)), component, values, pipeline };
    }
    case "slice": {
      const normal = (p.normal as Vec3) ?? [1, 0, 0];
      const origin = ((p.origin as Vec3) ?? center).slice() as Vec3;
      const wired = numberInput(graph, byId, node.id, "position");
      if (wired !== null) origin[normal.findIndex((v) => v !== 0) >= 0 ? normal.findIndex((v) => v !== 0) : 0] = wired;
      return { kind: "slice", origin, normal, pipeline };
    }
    case "volume":
      return { kind: "volume", variable: String(p.variable ?? firstScalar(false)), component, pipeline };
    case "streamlines":
      return {
        kind: "streamlines",
        vector: String(p.vector ?? firstVector(true)),
        seed: (p.seed as never) ?? { kind: "sphere", center, radius: diagonal(dataset.meta?.bounds) * 0.1, count: 50 },
        direction: (p.direction as "both") ?? "both",
        integrator: (p.integrator as "rk4") ?? "rk4",
        max_length: (p.max_length as number | null) ?? null,
        pipeline,
      };
    case "glyphs":
      return { kind: "glyphs", vector: String(p.vector ?? firstVector(false)), max_count: Number(p.max_count ?? 2000), pipeline };
    default:
      return { kind: "surface", pipeline };
  }
}

/** 그래프 전체 → 장면 출력에 이어진 시각화마다 계산 설정. 문제는 노드별로 모은다. */
export function compileGraph(graph: Graph, datasets: Dataset[]): Compiled {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const problems: Record<string, NodeProblem> = {};
  const outputs: CompiledOutput[] = [];
  const outputsNodes = graph.nodes.filter((n) => n.type === "scene_output");
  if (!outputsNodes.length && graph.nodes.some((n) => VISUAL.has(n.type))) {
    for (const n of graph.nodes.filter((x) => VISUAL.has(x.type))) problems[n.id] = { key: "graph.problem.noOutput", params: {} };
  }
  const seen = new Set<string>();
  for (const output of outputsNodes) {
    for (const edge of graph.edges.filter((e) => e.target === output.id)) {
      const node = byId.get(edge.source);
      if (!node || !VISUAL.has(node.type) || seen.has(node.id)) continue;
      seen.add(node.id);
      const { dataset: source, chain, problem } = upstream(graph, node.id);
      if (problem || !source) {
        problems[node.id] = problem ?? { key: "graph.problem.missingInput", params: { node: node.name } };
        continue;
      }
      const dataset = datasets.find((d) => d.id === Number(source.params.dataset_id));
      if (!dataset) {
        problems[source.id] = { key: "graph.problem.noDataset", params: {} };
        continue;
      }
      if (dataset.status !== "ready" || !dataset.meta || !["vtk", "vtu", "vtp", "vti"].includes(dataset.format)) {
        problems[source.id] = { key: "graph.problem.datasetNotVtk", params: { name: dataset.filename } };
        continue;
      }
      const pipeline = chain.map((n) => toStep(graph, byId, n));
      const params = toParams(graph, byId, node, dataset, pipeline);
      const issue = checkParams(params);
      if (issue) {
        problems[node.id] = { key: issue, params: {} };
        continue;
      }
      outputs.push({ nodeId: node.id, name: node.name, datasetId: dataset.id, params, color: (node.params.color as string) ?? null });
    }
  }
  return { outputs, problems };
}

/** 컴파일 결과를 장면에 반영. 노드가 만든 물체는 고치고, 없어진 노드의 물체는 지운다. 화면 설정은 남긴다. */
export function syncScene(scene: Scene, compiled: Compiled, datasets: Dataset[], graph: Graph): Scene {
  const nodeIds = new Set(graph.nodes.map((n) => n.id));
  const wanted = new Map(compiled.outputs.map((o) => [o.nodeId, o]));
  let objects: SceneObject[] = scene.objects.filter((o) => !o.source_node || !nodeIds.has(o.source_node) || wanted.has(o.source_node) || o.type !== "analysis");
  objects = objects.filter((o) => !(o.source_node && !nodeIds.has(o.source_node) && o.type === "analysis"));
  for (const output of compiled.outputs) {
    const dataset = datasets.find((d) => d.id === output.datasetId)!;
    const index = objects.findIndex((o) => o.source_node === output.nodeId);
    if (index >= 0) {
      const old = objects[index];
      objects[index] = {
        ...old,
        name: output.name,
        analysis: { dataset_id: output.datasetId, params: output.params },
        data: { ...old.data!, dataset_id: output.datasetId, ...(output.color ? { variable: output.color } : {}) },
      };
    } else {
      const created = analysisObject(dataset, output.params, output.name);
      if (output.color) created.data = { ...created.data!, variable: output.color };
      objects.push({ ...created, source_node: output.nodeId });
    }
  }
  return { ...scene, objects };
}

/** 이 연결을 더해도 되는지(종류 · 입력 하나 · 순환 없음). */
export function canConnect(graph: Graph, edge: Omit<GraphEdge, "id">): boolean {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const source = byId.get(edge.source);
  const target = byId.get(edge.target);
  if (!source || !target || source.id === target.id) return false;
  if (!compatible(source.type, edge.source_handle, target.type, edge.target_handle)) return false;
  const port = NODE_SPECS[target.type].inputs.find((p) => p.id === edge.target_handle);
  if (!port?.multiple && graph.edges.some((e) => e.target === edge.target && e.target_handle === edge.target_handle)) return false;
  const reach = new Set<string>([target.id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const e of graph.edges) {
      if (reach.has(e.source) && !reach.has(e.target)) {
        reach.add(e.target);
        grew = true;
      }
    }
  }
  return !reach.has(source.id);
}
