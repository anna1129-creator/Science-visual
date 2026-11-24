import type { Scene, SceneObject } from "@/lib/api/types";
import { newId } from "./defaults";

export type DropPosition = "before" | "after" | "inside";

/** 물체 하나 찾기. */
export function findObject(scene: Scene, id: string | null): SceneObject | undefined {
  return id ? scene.objects.find((o) => o.id === id) : undefined;
}

/** id 와 그 아래 모든 물체의 id. */
export function descendantIds(scene: Scene, id: string): Set<string> {
  const ids = new Set([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const obj of scene.objects) {
      if (obj.parent_id && ids.has(obj.parent_id) && !ids.has(obj.id)) {
        ids.add(obj.id);
        grew = true;
      }
    }
  }
  return ids;
}

/** 조상 중 하나라도 숨김 · 잠금이면 참. */
export function inherited(scene: Scene, id: string, flag: "hidden" | "locked"): boolean {
  let current = findObject(scene, id);
  const seen = new Set<string>();
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    if (flag === "hidden" ? !current.visible : current.locked) return true;
    current = findObject(scene, current.parent_id);
  }
  return false;
}

/** 맨 뒤(또는 부모 안)에 추가. */
export function addObject(scene: Scene, obj: SceneObject, parentId: string | null = null): Scene {
  return { ...scene, objects: [...scene.objects, { ...obj, parent_id: parentId }] };
}

/** 물체 일부 바꾸기. */
export function updateObject(scene: Scene, id: string, patch: Partial<SceneObject>): Scene {
  return { ...scene, objects: scene.objects.map((o) => (o.id === id ? { ...o, ...patch, id: o.id } : o)) };
}

/** 이름 바꾸기(앞뒤 공백 제거, 빈 이름은 무시). */
export function renameObject(scene: Scene, id: string, name: string): Scene {
  const clean = name.trim().slice(0, 120);
  return clean ? updateObject(scene, id, { name: clean }) : scene;
}

/** 물체와 그 아래를 모두 지우기. */
export function removeObject(scene: Scene, id: string): Scene {
  const gone = descendantIds(scene, id);
  return { ...scene, objects: scene.objects.filter((o) => !gone.has(o.id)) };
}

/** 물체(그룹이면 아래까지) 복제. 원래 바로 뒤에 놓는다. */
export function duplicateObject(scene: Scene, id: string, suffix: string): { scene: Scene; newId: string | null } {
  const source = findObject(scene, id);
  if (!source) return { scene, newId: null };
  const ids = descendantIds(scene, id);
  const remap = new Map<string, string>();
  for (const oid of ids) remap.set(oid, newId());
  const copies = scene.objects
    .filter((o) => ids.has(o.id))
    .map((o) => ({
      ...structuredClone(o),
      id: remap.get(o.id)!,
      parent_id: o.id === id ? o.parent_id : remap.get(o.parent_id!)!,
      name: o.id === id ? `${o.name}${suffix}`.slice(0, 120) : o.name,
    }));
  const lastIndex = Math.max(...scene.objects.map((o, i) => (ids.has(o.id) ? i : -1)));
  const objects = [...scene.objects.slice(0, lastIndex + 1), ...copies, ...scene.objects.slice(lastIndex + 1)];
  return { scene: { ...scene, objects }, newId: remap.get(id)! };
}

/** 고른 물체들을 새 그룹으로 묶기. 첫 물체 자리에 그룹을 둔다. */
export function groupObjects(scene: Scene, ids: string[], group: SceneObject): Scene {
  const chosen = scene.objects.filter((o) => ids.includes(o.id));
  if (chosen.length === 0) return scene;
  const parent = chosen[0].parent_id;
  const firstIndex = scene.objects.findIndex((o) => o.id === chosen[0].id);
  const objects = scene.objects.map((o) => (ids.includes(o.id) ? { ...o, parent_id: group.id } : o));
  objects.splice(firstIndex, 0, { ...group, parent_id: parent });
  return { ...scene, objects };
}

/** 그룹 풀기. 아이들은 그룹의 부모로 올라간다. */
export function ungroup(scene: Scene, id: string): Scene {
  const group = findObject(scene, id);
  if (!group || group.type !== "group") return scene;
  return {
    ...scene,
    objects: scene.objects.filter((o) => o.id !== id).map((o) => (o.parent_id === id ? { ...o, parent_id: group.parent_id } : o)),
  };
}

/** 끌어다 놓기. 자기 아래로는 옮길 수 없다. */
export function moveObject(scene: Scene, id: string, targetId: string, position: DropPosition): Scene {
  if (id === targetId) return scene;
  const target = findObject(scene, targetId);
  const moving = findObject(scene, id);
  if (!target || !moving) return scene;
  if (descendantIds(scene, id).has(targetId)) return scene;
  if (position === "inside" && target.type !== "group") return scene;
  const block = descendantIds(scene, id);
  const movingObjects = scene.objects.filter((o) => block.has(o.id));
  const rest = scene.objects.filter((o) => !block.has(o.id));
  const parentId = position === "inside" ? target.id : target.parent_id;
  const head = movingObjects.map((o) => (o.id === id ? { ...o, parent_id: parentId } : o));
  let index = rest.findIndex((o) => o.id === targetId);
  if (position !== "before") {
    const targetBlock = descendantIds({ ...scene, objects: rest }, targetId);
    index = Math.max(...rest.map((o, i) => (targetBlock.has(o.id) ? i : -1))) + 1;
  }
  return { ...scene, objects: [...rest.slice(0, index), ...head, ...rest.slice(index)] };
}

/** 데이터를 쓰는 물체가 있는지. */
export function usesDataset(scene: Scene, datasetId: number): boolean {
  return scene.objects.some((o) => o.data?.dataset_id === datasetId);
}
