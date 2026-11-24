"use client";

import { Handle, Position, type NodeProps } from "@xyflow/react";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { GraphNode } from "@/lib/api/types";
import type { NodeProblem } from "./compile";
import { NODE_SPECS, type Category } from "./nodeTypes";

export interface NodeData extends Record<string, unknown> {
  node: GraphNode;
  problem: NodeProblem | null;
  summary: string;
}

const STRIPE: Record<Category, string> = {
  input: "bg-ok",
  processing: "bg-warn",
  visualization: "bg-accent",
  output: "bg-info",
  layout: "bg-line",
};
const PORT_COLOR = { data: "#4c9aff", number: "#d29922", viz: "#3fb950" };

/** 노드 하나: 이름 · 종류 · 입출력 포트 · 문제 표시. */
export function GraphNodeView({ data, selected }: NodeProps) {
  const { t } = useI18n();
  const { node, problem, summary } = data as NodeData;
  const spec = NODE_SPECS[node.type];
  const rows = Math.max(spec.inputs.length, spec.outputs.length, 1);
  return (
    <div className={`min-w-[170px] rounded border bg-panel text-[11px] shadow ${selected ? "border-accent" : problem ? "border-err" : "border-line"}`}>
      <div className={`h-1 rounded-t ${STRIPE[spec.category]}`} />
      <div className="px-2 pt-1">
        <div className="truncate font-semibold text-ink">{node.name}</div>
        <div className="text-[10px] text-muted">{t(`node.type.${node.type}` as MessageKey)}</div>
      </div>
      <div className="relative px-2 py-1" style={{ minHeight: rows * 18 }}>
        {spec.inputs.map((port, i) => (
          <div key={port.id} className="absolute left-2 text-[10px] text-muted" style={{ top: 4 + i * 18 }}>
            <Handle type="target" position={Position.Left} id={port.id} style={{ top: 10 + i * 18, background: PORT_COLOR[port.kind] }} />
            {t(`node.port.${port.id}` as MessageKey)}
          </div>
        ))}
        {spec.outputs.map((port, i) => (
          <div key={port.id} className="absolute right-2 text-[10px] text-muted" style={{ top: 4 + i * 18 }}>
            {t(`node.port.${port.id}` as MessageKey)}
            <Handle type="source" position={Position.Right} id={port.id} style={{ top: 10 + i * 18, background: PORT_COLOR[port.kind] }} />
          </div>
        ))}
      </div>
      {summary ? <div className="truncate border-t border-line px-2 py-1 text-[10px] text-muted">{summary}</div> : null}
      {problem ? <div className="border-t border-err/40 px-2 py-1 text-[10px] text-err">{t(problem.key as MessageKey, problem.params)}</div> : null}
    </div>
  );
}

/** 그룹 틀. */
export function GraphGroupView({ data, selected }: NodeProps) {
  const { node } = data as NodeData;
  return (
    <div
      className={`h-full w-full rounded border border-dashed bg-panel-2/40 ${selected ? "border-accent" : "border-muted"}`}
      style={{ width: Number(node.params.width ?? 360), height: Number(node.params.height ?? 220) }}
    >
      <div className="px-2 py-1 text-[11px] font-semibold text-muted">{node.name}</div>
    </div>
  );
}
