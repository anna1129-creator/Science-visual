import type { GraphNodeType } from "@/lib/api/types";

export type PortKind = "data" | "number" | "viz";
export type Category = "input" | "processing" | "visualization" | "output" | "layout";

export interface PortSpec {
  id: string;
  kind: PortKind;
  multiple?: boolean;
}

export interface NodeSpec {
  type: GraphNodeType;
  category: Category;
  inputs: PortSpec[];
  outputs: PortSpec[];
  defaults: Record<string, unknown>;
}

const data = (id = "in"): PortSpec => ({ id, kind: "data" });
const out = (kind: PortKind): PortSpec[] => [{ id: "out", kind }];

/** 실제로 실행되는 노드. */
export const NODE_SPECS: Record<GraphNodeType, NodeSpec> = {
  dataset: { type: "dataset", category: "input", inputs: [], outputs: out("data"), defaults: { dataset_id: null } },
  parameter: { type: "parameter", category: "input", inputs: [], outputs: out("number"), defaults: { value: 0 } },
  threshold: {
    type: "threshold",
    category: "processing",
    inputs: [data(), { id: "lower", kind: "number" }, { id: "upper", kind: "number" }],
    outputs: out("data"),
    defaults: { variable: null, component: null, lower: 0, upper: 1 },
  },
  calculator: { type: "calculator", category: "processing", inputs: [data()], outputs: out("data"), defaults: { name: "result", association: "point", expression: "" } },
  resample: { type: "resample", category: "processing", inputs: [data()], outputs: out("data"), defaults: { dimensions: [32, 32, 32] } },
  cell_to_point: { type: "cell_to_point", category: "processing", inputs: [data()], outputs: out("data"), defaults: {} },
  surface: { type: "surface", category: "visualization", inputs: [data()], outputs: out("viz"), defaults: { color: null } },
  volume: { type: "volume", category: "visualization", inputs: [data()], outputs: out("viz"), defaults: { variable: null, component: null } },
  streamlines: {
    type: "streamlines",
    category: "visualization",
    inputs: [data()],
    outputs: out("viz"),
    defaults: { vector: null, seed: null, direction: "both", integrator: "rk4", max_length: null },
  },
  glyphs: { type: "glyphs", category: "visualization", inputs: [data()], outputs: out("viz"), defaults: { vector: null, max_count: 2000 } },
  contour: {
    type: "contour",
    category: "visualization",
    inputs: [data(), { id: "value", kind: "number" }],
    outputs: out("viz"),
    defaults: { variable: null, component: null, values: [] },
  },
  slice: {
    type: "slice",
    category: "visualization",
    inputs: [data(), { id: "position", kind: "number" }],
    outputs: out("viz"),
    defaults: { origin: null, normal: [1, 0, 0] },
  },
  scene_output: { type: "scene_output", category: "output", inputs: [{ id: "in", kind: "viz", multiple: true }], outputs: [], defaults: {} },
  group: { type: "group", category: "layout", inputs: [], outputs: [], defaults: { width: 360, height: 220 } },
};

/** 팔레트 순서. 아직 없는 노드는 Phase 를 붙여 눌리지 않게 보인다. */
export const PALETTE: { category: string; items: { type: GraphNodeType | string; phase: number | null; available: boolean }[] }[] = [
  {
    category: "input",
    items: [
      { type: "dataset", phase: 3, available: true },
      { type: "parameter", phase: 3, available: true },
      { type: "geometry", phase: null, available: false },
      { type: "image_reference", phase: null, available: false },
    ],
  },
  {
    category: "processing",
    items: [
      { type: "threshold", phase: 3, available: true },
      { type: "calculator", phase: 3, available: true },
      { type: "resample", phase: 3, available: true },
      { type: "cell_to_point", phase: 3, available: true },
    ],
  },
  {
    category: "visualization",
    items: [
      { type: "surface", phase: 3, available: true },
      { type: "volume", phase: 3, available: true },
      { type: "streamlines", phase: 3, available: true },
      { type: "glyphs", phase: 3, available: true },
      { type: "contour", phase: 3, available: true },
      { type: "slice", phase: 3, available: true },
      { type: "particle_tracing", phase: 4, available: false },
    ],
  },
  {
    category: "animation",
    items: [
      { type: "time_control", phase: 4, available: false },
      { type: "camera_path", phase: 4, available: false },
      { type: "particle_animation", phase: 4, available: false },
      { type: "variable_animation", phase: 4, available: false },
    ],
  },
  {
    category: "output",
    items: [
      { type: "scene_output", phase: 3, available: true },
      { type: "video_render", phase: 4, available: false },
      { type: "scientific_figure", phase: 5, available: false },
    ],
  },
];

/** 출력 포트 → 입력 포트로 이어도 되는지(종류가 같아야 한다). */
export function compatible(sourceType: GraphNodeType, sourceHandle: string, targetType: GraphNodeType, targetHandle: string): boolean {
  const from = NODE_SPECS[sourceType]?.outputs.find((p) => p.id === sourceHandle);
  const to = NODE_SPECS[targetType]?.inputs.find((p) => p.id === targetHandle);
  return Boolean(from && to && from.kind === to.kind);
}
