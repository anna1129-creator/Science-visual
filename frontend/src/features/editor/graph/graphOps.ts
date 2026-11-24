import type { Graph, GraphEdge, GraphNode, GraphNodeType } from "@/lib/api/types";
import { newId } from "../state/defaults";
import { NODE_SPECS } from "./nodeTypes";

/** 새 노드. */
export function makeNode(type: GraphNodeType, name: string, position: [number, number]): GraphNode {
  return { id: newId(), type, name, position, parent_id: null, params: structuredClone(NODE_SPECS[type].defaults) };
}

/** 노드 더하기. */
export function addNode(graph: Graph, node: GraphNode): Graph {
  return { ...graph, nodes: [...graph.nodes, node] };
}

/** 노드 고치기. */
export function updateNode(graph: Graph, id: string, patch: Partial<GraphNode>): Graph {
  return { ...graph, nodes: graph.nodes.map((n) => (n.id === id ? { ...n, ...patch, id } : n)) };
}

/** 노드 지우기(이어진 선 · 그룹 안 노드의 소속도 정리). */
export function removeNodes(graph: Graph, ids: Set<string>): Graph {
  const groups = graph.nodes.filter((n) => ids.has(n.id) && n.type === "group");
  const nodes = graph.nodes
    .filter((n) => !ids.has(n.id))
    .map((n) => {
      const group = groups.find((g) => g.id === n.parent_id);
      return group ? { ...n, parent_id: null, position: [n.position[0] + group.position[0], n.position[1] + group.position[1]] as [number, number] } : n;
    });
  return { nodes, edges: graph.edges.filter((e) => !ids.has(e.source) && !ids.has(e.target)) };
}

/** 선 더하기. */
export function addEdge(graph: Graph, edge: Omit<GraphEdge, "id">): Graph {
  return { ...graph, edges: [...graph.edges, { ...edge, id: newId() }] };
}

/** 선 지우기. */
export function removeEdges(graph: Graph, ids: Set<string>): Graph {
  return { ...graph, edges: graph.edges.filter((e) => !ids.has(e.id)) };
}

/** 고른 노드(와 그 사이 선) 복제. 새 아이디 · 조금 옆에. */
export function duplicateNodes(graph: Graph, ids: Set<string>, suffix: string, offset = 40): { graph: Graph; created: string[] } {
  const remap = new Map<string, string>();
  const copies = graph.nodes
    .filter((n) => ids.has(n.id) && n.type !== "group")
    .map((n) => {
      const id = newId();
      remap.set(n.id, id);
      return { ...structuredClone(n), id, name: `${n.name}${suffix}`.slice(0, 120), position: [n.position[0] + offset, n.position[1] + offset] as [number, number] };
    });
  const edges = graph.edges
    .filter((e) => remap.has(e.source) && remap.has(e.target))
    .map((e) => ({ ...e, id: newId(), source: remap.get(e.source)!, target: remap.get(e.target)! }));
  return { graph: { nodes: [...graph.nodes, ...copies], edges: [...graph.edges, ...edges] }, created: copies.map((c) => c.id) };
}

/** 고른 노드를 그룹 틀로 묶기. 위치는 그룹 기준으로 바꾼다. */
export function groupNodes(graph: Graph, ids: Set<string>, name: string): Graph {
  const members = graph.nodes.filter((n) => ids.has(n.id) && n.type !== "group" && n.parent_id === null);
  if (members.length === 0) return graph;
  const xs = members.map((n) => n.position[0]);
  const ys = members.map((n) => n.position[1]);
  const left = Math.min(...xs) - 20;
  const top = Math.min(...ys) - 40;
  const group: GraphNode = {
    id: newId(),
    type: "group",
    name,
    position: [left, top],
    parent_id: null,
    params: { width: Math.max(...xs) - left + 220, height: Math.max(...ys) - top + 140 },
  };
  const memberIds = new Set(members.map((n) => n.id));
  const nodes = graph.nodes.map((n) => (memberIds.has(n.id) ? { ...n, parent_id: group.id, position: [n.position[0] - left, n.position[1] - top] as [number, number] } : n));
  return { ...graph, nodes: [group, ...nodes] };
}

/** 저장해 둔 노드 묶음을 새 아이디로 넣기. */
export function insertGraph(graph: Graph, piece: Graph, offset: [number, number]): Graph {
  const remap = new Map(piece.nodes.map((n) => [n.id, newId()]));
  const nodes = piece.nodes.map((n) => ({
    ...structuredClone(n),
    id: remap.get(n.id)!,
    parent_id: n.parent_id ? (remap.get(n.parent_id) ?? null) : null,
    position: (n.parent_id ? n.position : [n.position[0] + offset[0], n.position[1] + offset[1]]) as [number, number],
  }));
  const edges = piece.edges
    .filter((e) => remap.has(e.source) && remap.has(e.target))
    .map((e) => ({ ...e, id: newId(), source: remap.get(e.source)!, target: remap.get(e.target)! }));
  const groups = nodes.filter((n) => n.type === "group");
  return { nodes: [...graph.nodes, ...groups, ...nodes.filter((n) => n.type !== "group")], edges: [...graph.edges, ...edges] };
}

/** 고른 노드 묶음 꺼내기(프리셋으로 저장할 때). 밖으로 이어진 선은 뺀다. */
export function extractGraph(graph: Graph, ids: Set<string>): Graph {
  const inside = new Set(graph.nodes.filter((n) => ids.has(n.id) || (n.parent_id !== null && ids.has(n.parent_id))).map((n) => n.id));
  return {
    nodes: graph.nodes.filter((n) => inside.has(n.id)).map((n) => (n.parent_id && !inside.has(n.parent_id) ? { ...n, parent_id: null } : n)),
    edges: graph.edges.filter((e) => inside.has(e.source) && inside.has(e.target)),
  };
}
