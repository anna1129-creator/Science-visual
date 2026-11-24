import type { Scene, SceneObject } from "@/lib/api/types";

export type ChangeCategory = "computation" | "visual" | "structure" | "view" | "camera";

export interface Change {
  kind: "added" | "removed" | "changed";
  target: "object" | "view" | "section" | "camera" | "graph" | "animation";
  objectId: string | null;
  name: string | null;
  path: string | null;
  category: ChangeCategory;
  before?: unknown;
  after?: unknown;
}

export interface HistoryLabel {
  key: string;
  params: Record<string, unknown>;
}

export interface HistoryEntry {
  scene: Scene;
  label: HistoryLabel;
  category: ChangeCategory;
  mergeKey: string;
  at: number;
}

const STRUCTURE_FIELDS = new Set(["name", "parent_id", "type", "source_node"]);
const ORDER: ChangeCategory[] = ["computation", "structure", "visual", "view", "camera"];

/** 바뀐 칸이 어느 종류인지. 계산 설정(다시 계산)과 화면 설정을 나눈다. */
export function categorize(target: Change["target"], path: string | null): ChangeCategory {
  if (target === "graph") return "computation";
  if (target === "camera") return "camera";
  if (target === "view" || target === "section" || target === "animation") return "view";
  if (path === null) return "structure";
  const head = path.split(".")[0];
  if (head === "analysis") return "computation";
  if (head === "data" && (path.startsWith("data.dataset_id") || path.startsWith("data.series_id"))) return "computation";
  if (STRUCTURE_FIELDS.has(head)) return "structure";
  return "visual";
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** 노드 위치 · 그룹 크기를 뺀 그래프(배치만 바뀐 것인지 보려고). */
function withoutLayout(graph: Scene["graph"] | undefined) {
  const nodes = (graph?.nodes ?? []).map(({ position: _p, ...rest }) => ({ ...rest, params: stripSize(rest.params) }));
  return { nodes, edges: graph?.edges ?? [] };
}

function stripSize(params: Record<string, unknown> | undefined) {
  const { width: _w, height: _h, ...rest } = params ?? {};
  return rest;
}

/** 두 값의 다른 칸(점 경로). 배열은 통째로 비교한다. */
function changedPaths(a: unknown, b: unknown, prefix = ""): { path: string; before: unknown; after: unknown }[] {
  const isObject = (v: unknown) => v !== null && typeof v === "object" && !Array.isArray(v);
  if (!isObject(a) || !isObject(b)) return same(a, b) ? [] : [{ path: prefix, before: a, after: b }];
  const out: { path: string; before: unknown; after: unknown }[] = [];
  const keys = new Set([...Object.keys(a as object), ...Object.keys(b as object)]);
  for (const key of keys) {
    const path = prefix ? `${prefix}.${key}` : key;
    out.push(...changedPaths((a as Record<string, unknown>)[key], (b as Record<string, unknown>)[key], path));
  }
  return out;
}

/** 장면 두 개의 차이(물체 추가 · 삭제 · 칸 변경, 보기 · 단면 · 카메라 · 노드 그래프). */
export function diffScenes(before: Scene, after: Scene): Change[] {
  const changes: Change[] = [];
  const old = new Map(before.objects.map((o) => [o.id, o]));
  const now = new Map(after.objects.map((o) => [o.id, o]));
  const object = (o: SceneObject, kind: Change["kind"]): Change => ({
    kind,
    target: "object",
    objectId: o.id,
    name: o.name,
    path: null,
    category: o.type === "analysis" ? "computation" : "structure",
  });
  for (const o of after.objects) if (!old.has(o.id)) changes.push(object(o, "added"));
  for (const o of before.objects) if (!now.has(o.id)) changes.push(object(o, "removed"));
  for (const o of after.objects) {
    const prev = old.get(o.id);
    if (!prev) continue;
    for (const c of changedPaths(prev, o)) {
      changes.push({ kind: "changed", target: "object", objectId: o.id, name: o.name, path: c.path, category: categorize("object", c.path), before: c.before, after: c.after });
    }
  }
  for (const target of ["view", "section", "camera", "graph", "animation"] as const) {
    const layoutOnly = target === "graph" && same(withoutLayout(before.graph), withoutLayout(after.graph));
    for (const c of changedPaths(before[target], after[target])) {
      const category = layoutOnly ? "view" : categorize(target, c.path);
      changes.push({ kind: "changed", target, objectId: null, name: null, path: c.path || null, category, before: c.before, after: c.after });
    }
  }
  const order = (a: Scene, b: Scene) => a.objects.map((o) => o.id).join() !== b.objects.map((o) => o.id).join();
  if (!changes.some((c) => c.target === "object") && order(before, after)) {
    changes.push({ kind: "changed", target: "object", objectId: null, name: null, path: "order", category: "structure" });
  }
  return changes;
}

/** 여러 변화 중 대표 종류(계산 > 구조 > 화면 > 보기 > 카메라). */
export function mainCategory(changes: Change[]): ChangeCategory {
  for (const category of ORDER) if (changes.some((c) => c.category === category)) return category;
  return "camera";
}

/** 연달아 같은 칸을 바꾸면(슬라이더 끌기) 한 번으로 묶기 위한 열쇠. */
export function mergeKey(changes: Change[]): string {
  return changes
    .map((c) => `${c.target}:${c.objectId ?? ""}:${c.kind}:${c.path ?? ""}`)
    .sort()
    .join("|");
}

/** 기록 줄 이름(번역 키와 값). */
export function describe(changes: Change[]): HistoryLabel {
  if (changes.length === 0) return { key: "history.nothing", params: {} };
  const first = changes[0];
  if (changes.length > 1 && new Set(changes.map((c) => c.objectId)).size > 1) return { key: "history.many", params: { count: changes.length } };
  if (first.kind === "added") return { key: "history.added", params: { name: first.name } };
  if (first.kind === "removed") return { key: "history.removed", params: { name: first.name } };
  if (first.target !== "object") return { key: `history.${first.target}`, params: {} };
  return { key: "history.changed", params: { name: first.name, field: (first.path ?? "").split(".").slice(0, 2).join(".") } };
}

export const HISTORY_LIMIT = 100;
export const MERGE_MS = 800;

/** 기록에 넣을지 · 앞 기록과 묶을지. 카메라만 바뀐 것은 넣지 않는다. */
export function nextHistory(past: HistoryEntry[], before: Scene, after: Scene, now: number): HistoryEntry[] {
  const changes = diffScenes(before, after);
  const category = mainCategory(changes);
  if (changes.length === 0 || category === "camera") return past;
  const key = mergeKey(changes);
  const last = past[past.length - 1];
  if (last && last.mergeKey === key && now - last.at < MERGE_MS) {
    return [...past.slice(0, -1), { ...last, at: now }];
  }
  return [...past, { scene: before, label: describe(changes), category, mergeKey: key, at: now }].slice(-HISTORY_LIMIT);
}
