"use client";

import { useEffect, useState } from "react";
import { Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Dataset, Graph, GraphNode, Vec3 } from "@/lib/api/types";
import { parseFinite } from "@/lib/format";
import { NumberField } from "../inspector/NumberField";
import { Vec3Field } from "../inspector/sections";
import { upstream, toStep, variablesAfter, type NodeProblem } from "./compile";

/** 이 노드 입력에서 쓸 수 있는 변수(앞 단계를 거친 뒤). */
function available(graph: Graph, node: GraphNode, datasets: Dataset[]) {
  const { dataset: source, chain } = upstream(graph, node.id);
  const dataset = source ? datasets.find((d) => d.id === Number(source.params.dataset_id)) : undefined;
  if (!dataset) return { dataset: undefined, vars: {} as Record<string, number> };
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const steps = chain.map((n) => toStep(graph, byId, n));
  return { dataset, vars: variablesAfter(dataset, steps).vars };
}

/** 고른 노드의 설정. 바꾸면 그래프에 저장되고 '실행'해야 계산한다. */
export function NodeParams({
  graph,
  node,
  datasets,
  problem,
  onChange,
}: {
  graph: Graph;
  node: GraphNode;
  datasets: Dataset[];
  problem: NodeProblem | null;
  onChange: (patch: Partial<GraphNode>) => void;
}) {
  const { t } = useI18n();
  const p = node.params;
  const set = (patch: Record<string, unknown>) => onChange({ params: { ...p, ...patch } });
  const { dataset, vars } = available(graph, node, datasets);
  const keys = Object.keys(vars);
  const scalars = keys.filter((k) => vars[k] === 1 || vars[k] === 3);
  const vectors = keys.filter((k) => vars[k] === 3);
  const pick = (label: MessageKey, value: unknown, options: string[], onPick: (v: string | null) => void, allowNone = false) => (
    <Field label={t(label)}>
      <Select value={String(value ?? "")} onChange={(e) => onPick(e.target.value || null)}>
        {allowNone || !value ? <option value="">{allowNone ? t("inspector.solidColor") : "—"}</option> : null}
        {options.map((k) => (
          <option key={k} value={k}>
            {k.replace(":", " · ")}
            {vars[k] > 1 ? ` (${vars[k]})` : ""}
          </option>
        ))}
      </Select>
    </Field>
  );

  return (
    <div className="flex flex-col gap-2 p-2 text-[12px]">
      <Field label={t("common.name")}>
        <TextInput key={node.id} defaultValue={node.name} maxLength={120} onBlur={(e) => e.target.value.trim() && onChange({ name: e.target.value.trim() })} />
      </Field>
      <div className="text-[11px] text-muted">{t(`node.help.${node.type}` as MessageKey)}</div>
      {problem ? <Notice tone="error">{t(problem.key as MessageKey, problem.params)}</Notice> : null}

      {node.type === "dataset" ? (
        <Field label={t("inspector.dataset")}>
          <Select value={String(p.dataset_id ?? "")} onChange={(e) => set({ dataset_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">—</option>
            {datasets.map((d) => (
              <option key={d.id} value={d.id} disabled={d.status !== "ready" || !["vtk", "vtu", "vtp", "vti"].includes(d.format)}>
                {d.filename}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {node.type === "parameter" ? <NumberField label={t("node.port.value")} value={Number(p.value ?? 0)} min={-100} max={100} onCommit={(value) => set({ value })} /> : null}

      {node.type === "threshold" ? (
        <>
          {pick("inspector.variable", p.variable, scalars, (variable) => set({ variable, component: null }))}
          <NumberField label={t("analysis.lower")} value={Number(p.lower ?? 0)} min={-100} max={100} onCommit={(lower) => set({ lower })} />
          <NumberField label={t("analysis.upper")} value={Number(p.upper ?? 1)} min={-100} max={100} onCommit={(upper) => set({ upper })} />
          <p className="text-[11px] text-muted">{t("node.wiredHint")}</p>
        </>
      ) : null}

      {node.type === "calculator" ? (
        <>
          <Field label={t("node.outputName")}>
            <TextInput value={String(p.name ?? "")} maxLength={41} onChange={(e) => set({ name: e.target.value })} />
          </Field>
          <Field label={t("node.association")}>
            <Select value={String(p.association ?? "point")} onChange={(e) => set({ association: e.target.value })}>
              <option value="point">{t("inspector.point")}</option>
              <option value="cell">{t("inspector.cell")}</option>
            </Select>
          </Field>
          <ExpressionField value={String(p.expression ?? "")} onChange={(expression) => set({ expression })} />
          <p className="text-[11px] text-muted">{t("node.calculatorHelp", { names: keys.filter((k) => k.startsWith(`${p.association ?? "point"}:`)).map((k) => k.split(":")[1]).join(", ") || "—" })}</p>
        </>
      ) : null}

      {node.type === "resample" ? (
        <>
          {(["x", "y", "z"] as const).map((axis, i) => (
            <NumberField
              key={axis}
              label={t("node.cells", { axis: axis.toUpperCase() })}
              value={(p.dimensions as Vec3)[i]}
              min={2}
              max={256}
              step={1}
              check={(v) => (Number.isInteger(v) && v >= 2 && v <= 256 ? null : "inspector.invalidNumber")}
              onCommit={(v) => {
                const dims = [...(p.dimensions as Vec3)] as Vec3;
                dims[i] = v;
                set({ dimensions: dims });
              }}
            />
          ))}
          <p className="text-[11px] text-warn">{t("node.resampleNote")}</p>
        </>
      ) : null}
      {node.type === "cell_to_point" ? <p className="text-[11px] text-warn">{t("node.averageNote")}</p> : null}

      {node.type === "contour" ? (
        <>
          {pick("inspector.variable", p.variable, keys.filter((k) => k.startsWith("point:")), (variable) => set({ variable }))}
          <ValuesField values={(p.values as number[]) ?? []} onChange={(values) => set({ values })} />
          <p className="text-[11px] text-muted">{t("node.wiredHint")}</p>
        </>
      ) : null}
      {node.type === "volume" ? pick("inspector.variable", p.variable, scalars, (variable) => set({ variable })) : null}
      {node.type === "glyphs" ? (
        <>
          {pick("analysis.vector", p.vector, vectors, (vector) => set({ vector }))}
          <NumberField label={t("analysis.maxCount")} value={Number(p.max_count ?? 2000)} min={1} max={20000} step={1} onCommit={(max_count) => set({ max_count })} />
        </>
      ) : null}
      {node.type === "streamlines" ? (
        <>
          {pick("analysis.vector", p.vector, vectors.filter((k) => k.startsWith("point:")), (vector) => set({ vector }))}
          <Field label={t("analysis.direction")}>
            <Select value={String(p.direction ?? "both")} onChange={(e) => set({ direction: e.target.value })}>
              <option value="both">{t("analysis.direction.both")}</option>
              <option value="forward">{t("analysis.direction.forward")}</option>
              <option value="backward">{t("analysis.direction.backward")}</option>
            </Select>
          </Field>
          <Field label={t("analysis.integrator")}>
            <Select value={String(p.integrator ?? "rk4")} onChange={(e) => set({ integrator: e.target.value })}>
              <option value="rk2">RK2</option>
              <option value="rk4">RK4</option>
              <option value="rk45">RK45</option>
            </Select>
          </Field>
          <p className="text-[11px] text-muted">{t("node.seedDefault")}</p>
        </>
      ) : null}
      {node.type === "slice" ? (
        <>
          {p.origin ? (
            <Vec3Field label={t("analysis.origin")} value={p.origin as Vec3} min={-10} max={10} onCommit={(origin) => set({ origin })} />
          ) : (
            <p className="text-[11px] text-muted">{t("node.originDefault")}</p>
          )}
          <div className="flex gap-1">
            {(["x", "y", "z"] as const).map((axis, i) => (
              <button key={axis} className="rounded border border-line px-2 py-0.5" onClick={() => set({ normal: [0, 1, 2].map((j) => (j === i ? 1 : 0)) })}>
                {t("analysis.normalAxis", { axis: axis.toUpperCase() })}
              </button>
            ))}
          </div>
        </>
      ) : null}
      {["surface", "volume", "streamlines", "glyphs", "contour", "slice"].includes(node.type) && dataset ? (
        pick("node.colorBy", p.color, keys, (color) => set({ color }), true)
      ) : null}
    </div>
  );
}

/** 식 칸(벗어날 때 저장). */
function ExpressionField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t } = useI18n();
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return (
    <Field label={t("node.expression")}>
      <TextInput className="font-mono" value={text} maxLength={500} placeholder="sqrt(U[0]**2 + U[1]**2)" onChange={(e) => setText(e.target.value)} onBlur={() => onChange(text)} />
    </Field>
  );
}

/** 등값 여러 개. */
function ValuesField({ values, onChange }: { values: number[]; onChange: (v: number[]) => void }) {
  const { t } = useI18n();
  const [text, setText] = useState(values.join(", "));
  useEffect(() => setText(values.join(", ")), [values.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  const commit = () => {
    const parts = text.split(/[,\s]+/).filter(Boolean).map(parseFinite);
    if (parts.every((x) => x !== null)) onChange(parts as number[]);
  };
  return (
    <Field label={t("analysis.isovalues")} hint={t("node.valuesHint")}>
      <TextInput className="num" value={text} onChange={(e) => setText(e.target.value)} onBlur={commit} />
    </Field>
  );
}
