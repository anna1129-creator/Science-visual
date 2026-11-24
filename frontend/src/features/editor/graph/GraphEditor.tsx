"use client";

import "@xyflow/react/dist/style.css";
import {
  applyNodeChanges,
  Background,
  Controls,
  ReactFlow,
  type Connection,
  type Edge,
  type EdgeChange,
  type Node,
  type NodeChange,
} from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import { PromptDialog } from "@/components/Dialog";
import { Badge, Button, Notice, Select } from "@/components/ui";
import { useTheme } from "@/features/shell/ThemeProvider";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { presets as presetApi } from "@/lib/api/endpoints";
import type { Dataset, Graph, GraphNode, GraphNodeType, Preset } from "@/lib/api/types";
import { useAsync } from "@/lib/useAsync";
import { useEditor } from "../state/store";
import { canConnect, compileGraph, syncScene } from "./compile";
import { addEdge, addNode, duplicateNodes, extractGraph, groupNodes, insertGraph, makeNode, removeEdges, removeNodes, updateNode } from "./graphOps";
import { GraphGroupView, GraphNodeView, type NodeData } from "./GraphNodeView";
import { NodeParams } from "./NodeParams";
import { PALETTE } from "./nodeTypes";

const NODE_TYPES = { svs: GraphNodeView, svsGroup: GraphGroupView };

/** 노드 설정 요약(노드 아래 한 줄). */
function summary(node: GraphNode, datasets: Dataset[]): string {
  const p = node.params;
  switch (node.type) {
    case "dataset":
      return datasets.find((d) => d.id === Number(p.dataset_id))?.filename ?? "";
    case "parameter":
      return String(p.value);
    case "threshold":
      return `${p.variable ?? "?"} ∈ [${p.lower}, ${p.upper}]`;
    case "calculator":
      return `${p.name} = ${p.expression}`;
    case "resample":
      return (p.dimensions as number[]).join("×");
    case "contour":
      return `${p.variable ?? "auto"} = ${(p.values as number[]).join(", ") || "auto"}`;
    default:
      return typeof p.variable === "string" ? p.variable : typeof p.vector === "string" ? p.vector : "";
  }
}

/** 그래프 → React Flow 노드(그룹이 먼저). */
function toFlow(graph: Graph, problems: Record<string, { key: string; params: Record<string, unknown> }>, datasets: Dataset[], selected: Set<string>): Node[] {
  const ordered = [...graph.nodes.filter((n) => n.type === "group"), ...graph.nodes.filter((n) => n.type !== "group")];
  return ordered.map((node) => ({
    id: node.id,
    type: node.type === "group" ? "svsGroup" : "svs",
    position: { x: node.position[0], y: node.position[1] },
    parentId: node.parent_id ?? undefined,
    selected: selected.has(node.id),
    style: node.type === "group" ? { width: Number(node.params.width ?? 360), height: Number(node.params.height ?? 220) } : undefined,
    zIndex: node.type === "group" ? -1 : 1,
    data: { node, problem: problems[node.id] ?? null, summary: summary(node, datasets) } satisfies NodeData,
  }));
}

/** 노드 편집기: 데이터 → 처리 → 시각화 → 장면. '실행'하면 장면 물체를 만들고 서버가 계산한다. */
export function GraphEditor({ datasets }: { datasets: Dataset[] }) {
  const { t } = useI18n();
  const { theme } = useTheme();
  const graph = useEditor((s) => s.scene.graph);
  const edit = useEditor((s) => s.edit);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [nodes, setNodes] = useState<Node[]>([]);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const saved = useAsync(() => presetApi.list("graph"), []);
  const compiled = useMemo(() => compileGraph(graph, datasets), [graph, datasets]);

  useEffect(() => setNodes(toFlow(graph, compiled.problems, datasets, selected)), [graph, compiled, datasets]); // eslint-disable-line react-hooks/exhaustive-deps

  const edges: Edge[] = graph.edges.map((e) => ({ id: e.id, source: e.source, sourceHandle: e.source_handle, target: e.target, targetHandle: e.target_handle }));
  const change = (fn: (g: Graph) => Graph) => edit((s) => ({ ...s, graph: fn(s.graph) }));
  const one = selected.size === 1 ? graph.nodes.find((n) => selected.has(n.id)) : undefined;

  const onNodesChange = (changes: NodeChange[]) => {
    setNodes((current) => applyNodeChanges(changes, current));
    const removed = new Set(changes.filter((c) => c.type === "remove").map((c) => c.id));
    if (removed.size) change((g) => removeNodes(g, removed));
    const picked = changes.filter((c) => c.type === "select");
    if (picked.length) {
      setSelected((prev) => {
        const next = new Set(prev);
        for (const c of picked) if (c.type === "select") (c.selected ? next.add(c.id) : next.delete(c.id));
        return next;
      });
    }
  };

  const onNodeDragStop = (_: unknown, __: Node, dragged: Node[]) => {
    const moved = new Map(dragged.map((n) => [n.id, [Math.round(n.position.x), Math.round(n.position.y)] as [number, number]]));
    change((g) => ({ ...g, nodes: g.nodes.map((n) => (moved.has(n.id) ? { ...n, position: moved.get(n.id)! } : n)) }));
  };

  const onEdgesChange = (changes: EdgeChange[]) => {
    const removed = new Set(changes.filter((c) => c.type === "remove").map((c) => c.id));
    if (removed.size) change((g) => removeEdges(g, removed));
  };

  const asEdge = (c: Connection | Edge) => ({ source: c.source, source_handle: c.sourceHandle ?? "out", target: c.target, target_handle: c.targetHandle ?? "in" });
  const onConnect = (c: Connection) => {
    if (canConnect(graph, asEdge(c))) change((g) => addEdge(g, asEdge(c)));
  };

  const add = (type: GraphNodeType) => {
    const index = graph.nodes.length;
    const node = makeNode(type, t(`node.type.${type}` as MessageKey), [40 + (index % 6) * 30, 40 + (index % 6) * 30]);
    change((g) => addNode(g, node));
    setSelected(new Set([node.id]));
  };

  const run = () => {
    const result = compileGraph(graph, datasets);
    edit((s) => syncScene(s, result, datasets, s.graph));
    const problems = Object.keys(result.problems).length;
    setMessage(
      problems
        ? { tone: "error", text: t("graph.runProblems", { outputs: result.outputs.length, problems }) }
        : { tone: "ok", text: t("graph.runDone", { outputs: result.outputs.length }) },
    );
  };

  return (
    <div className="flex h-full min-h-0">
      <div className="flex w-44 shrink-0 flex-col gap-2 overflow-auto border-r border-line p-2">
        {PALETTE.map((group) => (
          <div key={group.category}>
            <div className="mb-1 text-[10px] font-semibold tracking-wide text-muted uppercase">{t(`node.category.${group.category}` as MessageKey)}</div>
            <div className="flex flex-col gap-0.5">
              {group.items.map((item) =>
                item.available ? (
                  <button key={item.type} className="rounded px-1.5 py-0.5 text-left text-[11px] hover:bg-panel-2" onClick={() => add(item.type as GraphNodeType)}>
                    + {t(`node.type.${item.type}` as MessageKey)}
                  </button>
                ) : (
                  <span key={item.type} className="flex items-center justify-between gap-1 px-1.5 py-0.5 text-[11px] text-muted/60" title={t("nav.notAvailable")}>
                    <span className="truncate">{t(`node.type.${item.type}` as MessageKey)}</span>
                    <span className="shrink-0 text-[9px]">{item.phase ? t("nav.phase", { phase: item.phase }) : t("nav.planned")}</span>
                  </span>
                ),
              )}
            </div>
          </div>
        ))}
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-1 border-b border-line p-1">
          <Button variant="primary" onClick={run} title={t("graph.runHelp")}>
            {t("graph.run")}
          </Button>
          <Button disabled={!selected.size} onClick={() => change((g) => duplicateNodes(g, selected, t("hierarchy.copySuffix")).graph)}>
            {t("common.duplicate")}
          </Button>
          <Button disabled={!selected.size} onClick={() => change((g) => groupNodes(g, selected, t("node.type.group")))}>
            {t("graph.group")}
          </Button>
          <Button variant="danger" disabled={!selected.size} onClick={() => change((g) => removeNodes(g, selected))}>
            {t("common.delete")}
          </Button>
          <Button disabled={!selected.size} onClick={() => setSaving(true)}>
            {t("graph.savePreset")}
          </Button>
          <Select
            className="w-auto"
            value=""
            aria-label={t("graph.insertPreset")}
            onChange={(e) => {
              const preset = (saved.data ?? []).find((p: Preset) => String(p.id) === e.target.value);
              if (preset) change((g) => insertGraph(g, preset.data as unknown as Graph, [60, 60]));
            }}
          >
            <option value="">{t("graph.insertPreset")}</option>
            {(saved.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
          <span className="ml-auto flex items-center gap-1 text-[11px] text-muted">
            <Badge>{t("graph.outputs", { count: compiled.outputs.length })}</Badge>
            {Object.keys(compiled.problems).length ? <Badge tone="err">{t("graph.problems", { count: Object.keys(compiled.problems).length })}</Badge> : null}
          </span>
        </div>
        {message ? (
          <div className="p-1">
            <Notice tone={message.tone} action={<Button variant="ghost" onClick={() => setMessage(null)}>✕</Button>}>
              {message.text}
            </Notice>
          </div>
        ) : null}
        <div className="min-h-0 flex-1">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeDragStop={onNodeDragStop}
            isValidConnection={(c) => canConnect(graph, asEdge(c))}
            colorMode={theme === "light" ? "light" : "dark"}
            deleteKeyCode={["Delete", "Backspace"]}
            fitView
            proOptions={{ hideAttribution: false }}
          >
            <Background gap={16} />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
        {graph.nodes.length === 0 ? <p className="p-2 text-[11px] text-muted">{t("graph.empty")}</p> : null}
      </div>
      <div className="w-64 shrink-0 overflow-auto border-l border-line">
        {one ? (
          <NodeParams graph={graph} node={one} datasets={datasets} problem={compiled.problems[one.id] ?? null} onChange={(patch) => change((g) => updateNode(g, one.id, patch))} />
        ) : (
          <p className="p-2 text-[11px] text-muted">{t("graph.selectNode")}</p>
        )}
      </div>
      {saving ? (
        <PromptDialog
          title={t("graph.savePreset")}
          confirmLabel={t("common.save")}
          onClose={() => setSaving(false)}
          onConfirm={(name) => {
            setSaving(false);
            void presetApi.save("graph", name, extractGraph(graph, selected)).then(() => saved.reload(), (e) => setMessage({ tone: "error", text: String(e) }));
          }}
        />
      ) : null}
    </div>
  );
}
