import type { Dataset, LightProps, ObjectType, Scene, SceneObject, ShapeKind } from "@/lib/api/types";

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
    view: { grid: true, axes: true, up_axis: "y", background: "#0d1117" },
    section: { enabled: false, axis: "x", position: 0, flip: false },
    camera: null,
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
  };
}

/** 기본 도형. */
export function geometryObject(kind: ShapeKind, name: string): SceneObject {
  return { ...baseObject("geometry", name), shape: { kind, size: kind === "plane" ? [2, 2, 1] : [1, 1, 1] } };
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

/** 데이터 물체. 좌표 열이 아닌 첫 스칼라 변수로 색을 칠한다(없으면 좌표라도). */
export function datasetObject(dataset: Dataset): SceneObject {
  const variables = dataset.display?.variables ?? [];
  const coordinates = new Set(Object.values(dataset.meta?.coordinates.columns ?? {}).filter(Boolean));
  const physical = variables.filter((v) => !coordinates.has(v.name));
  const first = physical.find((v) => v.components === 1) ?? physical[0] ?? variables.find((v) => v.components === 1) ?? variables[0];
  return {
    ...baseObject("dataset", dataset.filename),
    data: {
      dataset_id: dataset.id,
      variable: first ? first.key : null,
      component: first && first.components > 1 ? "magnitude" : null,
      color_map: "viridis",
      range: { mode: "auto", min: null, max: null },
      point_size: 3,
    },
  };
}

/** 그룹. */
export function groupObject(name: string): SceneObject {
  return baseObject("group", name);
}
