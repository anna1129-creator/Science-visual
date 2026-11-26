import type { AnalysisParams, Animation, ChiralSource, ChiralStructure, DataBinding, Dataset, Effects, Helix, LightProps, Material, ObjectType, Publication, Scene, SceneObject, Series, Shape, ShapeKind } from "@/lib/api/types";

/** 나선 기본값(서버 scene.Helix 기본값과 같다). */
export const HELIX_DEFAULTS: Helix = { handedness: "right", turns: 3, radius: 0.5, pitch: 0.4, tube_radius: 0.05 };

/** 장면 물체 아이디(서버 규칙 ^[A-Za-z0-9_-]{1,64}$). */
export function newId(): string {
  const random = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Math.random()}`;
  return `o${random.replace(/[^a-zA-Z0-9]/g, "").slice(0, 20)}`;
}

/** 빈 장면. 서버 기본값과 같다. */
export function emptyScene(): Scene {
  return {
    version: 1,
    objects: [],
    view: { grid: true, axes: true, up_axis: "y", background: "#0d1117", look: null },
    section: { enabled: false, axis: "x", position: 0, flip: false },
    camera: null,
    graph: { nodes: [], edges: [] },
    animation: emptyAnimation(),
    publication: emptyPublication(),
  };
}

/** 제출처 미정 · 허용 기록 없음(서버 기본값과 같다). */
export function emptyPublication(): Publication {
  return { venue: null, custom: null, approvals: [] };
}

/** 빈 타임라인(서버 기본값과 같다). */
export function emptyAnimation(): Animation {
  return {
    duration: 10,
    fps: 30,
    interpolation: "smooth",
    camera: [],
    tracks: [],
    data_time: { enabled: false, steps_per_second: 1, start_step: 0, loop: false },
    particles: [],
    captions: [],
    effects: emptyEffects(),
    cuts: [],
  };
}

/** 효과 기본값(서버 Effects 와 같다). */
export function emptyEffects(): Effects {
  return { scale_bar: false, fade_cuts: false, fade_seconds: 0.5, dust: false, dust_count: 120, light_sweep: false, sweep_degrees: 40 };
}

/** 예전에 저장한 장면(타임라인 · 그래프 없음)에 기본값 채우기. */
export function normalizeScene(scene: Scene): Scene {
  return {
    ...scene,
    graph: scene.graph ?? { nodes: [], edges: [] },
    animation: scene.animation ?? emptyAnimation(),
    publication: scene.publication ?? emptyPublication(),
  };
}

/** 종류별 기본 물체. */
export function baseObject(type: ObjectType, name: string): SceneObject {
  return {
    id: newId(),
    name,
    type,
    parent_id: null,
    visible: true,
    locked: false,
    transform: { position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1] },
    opacity: 1,
    wireframe: false,
    material: { base_color: "#9aa4b2", roughness: 0.6, metalness: 0 },
    shape: null,
    data: null,
    light: null,
    analysis: null,
  };
}

/** 데이터 화면 설정 기본값(서버 기본값과 같다). */
export function binding(datasetId: number, variable: string | null, components: number): DataBinding {
  return {
    dataset_id: datasetId,
    variable,
    component: components > 1 ? "magnitude" : null,
    color_map: "viridis",
    range: { mode: "auto", min: null, max: null },
    point_size: 3,
    series_id: null,
    time_index: 0,
    line_width: 2,
    glyph_scale: 1,
  };
}

/** 기본 도형. */
export function geometryObject(kind: ShapeKind, name: string): SceneObject {
  const shape: Shape = { kind, size: kind === "plane" ? [2, 2, 1] : [1, 1, 1] };
  if (kind === "helix") shape.helix = { ...HELIX_DEFAULTS };
  return { ...baseObject("geometry", name), shape };
}

/** 카이랄 구조(nm). 재질은 금속에 맞춘 보기 색(계산과 무관). */
export function chiralObject(chiral: ChiralStructure, sources: Record<string, ChiralSource>, material: Material, name: string): SceneObject {
  return { ...baseObject("geometry", name), material, shape: { kind: "chiral", size: [1, 1, 1], helix: null, chiral, sources } };
}

/** 조명. */
export function lightObject(kind: LightProps["kind"], name: string): SceneObject {
  const obj = baseObject("light", name);
  return {
    ...obj,
    transform: { ...obj.transform, position: kind === "directional" ? [5, 8, 5] : [0, 0, 0] },
    light: { kind, intensity: kind === "ambient" ? 0.4 : 1.2, color: "#ffffff" },
  };
}

/** 색을 칠할 첫 변수: 좌표 · 시간 열이 아닌 첫 스칼라(없으면 좌표라도). */
function firstVariable(dataset: Dataset) {
  const variables = dataset.display?.variables ?? [];
  const skip = new Set(Object.values(dataset.meta?.coordinates.columns ?? {}).filter(Boolean));
  if (dataset.meta?.time?.column) skip.add(dataset.meta.time.column);
  const physical = variables.filter((v) => !skip.has(v.name));
  return physical.find((v) => v.components === 1) ?? physical[0] ?? variables.find((v) => v.components === 1) ?? variables[0];
}

/** 데이터 물체. */
export function datasetObject(dataset: Dataset): SceneObject {
  const first = firstVariable(dataset);
  return { ...baseObject("dataset", dataset.filename), data: binding(dataset.id, first?.key ?? null, first?.components ?? 1) };
}

/** 시계열 물체: 첫 시각의 데이터셋으로 시작. */
export function seriesObject(series: Series, first: Dataset): SceneObject {
  const obj = datasetObject(first);
  return { ...obj, name: series.name, data: { ...obj.data!, series_id: series.id, time_index: 0 } };
}

/** 계산 물체. 색은 계산에 쓴 변수로 시작한다. */
export function analysisObject(dataset: Dataset, params: AnalysisParams, name: string): SceneObject {
  const variables = dataset.meta?.variables ?? [];
  const fallback = variables.find((v) => v.association === "point" && v.components === 1) ?? variables[0];
  const key = "variable" in params ? params.variable : "vector" in params ? params.vector : (fallback?.key ?? null);
  const components = dataset.meta?.variables.find((v) => v.key === key)?.components ?? 1;
  const data = binding(dataset.id, key, components);
  if ("component" in params && params.component !== null) data.component = params.component;
  return { ...baseObject("analysis", name), analysis: { dataset_id: dataset.id, params }, data };
}

/** 그룹. */
export function groupObject(name: string): SceneObject {
  return baseObject("group", name);
}
