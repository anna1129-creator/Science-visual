import type { Scene, SceneObject } from "@/lib/api/types";

export interface TreeRow {
  object: SceneObject;
  depth: number;
  hasChildren: boolean;
}

/** 장면 → 화면 줄(부모 아래에 아이, 배열 순서 유지). 접힌 그룹의 아이는 뺀다. */
export function flattenTree(scene: Scene, collapsed: Set<string> = new Set()): TreeRow[] {
  const children = new Map<string | null, SceneObject[]>();
  for (const obj of scene.objects) {
    const key = obj.parent_id ?? null;
    children.set(key, [...(children.get(key) ?? []), obj]);
  }
  const rows: TreeRow[] = [];
  const visit = (parent: string | null, depth: number) => {
    for (const obj of children.get(parent) ?? []) {
      const kids = children.get(obj.id) ?? [];
      rows.push({ object: obj, depth, hasChildren: kids.length > 0 });
      if (!collapsed.has(obj.id)) visit(obj.id, depth + 1);
    }
  };
  visit(null, 0);
  return rows;
}

/** 부모 id → 아이 목록(배열 순서). */
export function childrenOf(scene: Scene, parentId: string | null): SceneObject[] {
  return scene.objects.filter((o) => (o.parent_id ?? null) === parentId);
}
