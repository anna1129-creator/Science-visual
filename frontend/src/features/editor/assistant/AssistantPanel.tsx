"use client";

import { useState } from "react";
import { Badge, Button, KeyValues, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { assistant, datasets as datasetApi } from "@/lib/api/endpoints";
import type { AnalysisParams, AssistantAction, AssistantPlan, Dataset, OutlierReport } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { useEditor } from "../state/store";
import { applyPlan } from "./applyPlan";

const EXAMPLES: MessageKey[] = ["assistant.example.velocity", "assistant.example.pressure", "assistant.example.streamlines", "assistant.example.paper", "assistant.example.outliers"];

/** 계산 설정을 한 줄로(값 · 변수 이름은 번역하지 않는다). */
function settingsText(params: AnalysisParams): string {
  const parts = Object.entries(params)
    .filter(([key, value]) => key !== "kind" && key !== "pipeline" && value !== null && value !== undefined)
    .map(([key, value]) => `${key}=${typeof value === "object" ? JSON.stringify(value) : String(value)}`);
  const text = parts.join(", ");
  return text.length > 160 ? `${text.slice(0, 157)}…` : text || "—";
}

/** 명령 어시스턴트(규칙 기반, 밖으로 보내지 않음). 계획을 보여 주고 '적용'해야 바꾼다. */
export function AssistantPanel({ projectId, datasets }: { projectId: number; datasets: Dataset[] }) {
  const { t, tError } = useI18n();
  const edit = useEditor((s) => s.edit);
  const send = useEditor((s) => s.send);
  const select = useEditor((s) => s.select);
  const [text, setText] = useState("");
  const [plan, setPlan] = useState<AssistantPlan | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [reports, setReports] = useState<OutlierReport[]>([]);
  const [applied, setApplied] = useState(false);

  const ask = async (command: string) => {
    if (!command.trim()) return;
    setBusy(true);
    setError(null);
    setApplied(false);
    setReports([]);
    try {
      const state = useEditor.getState();
      setPlan(await assistant.plan(projectId, command, state.scene, state.selectedId));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!plan) return;
    const result = applyPlan(useEditor.getState().scene, plan.actions, datasets, (kind, file) => `${t(`analysis.${kind}` as MessageKey)} · ${file}`);
    edit(() => result.scene);
    if (result.added.length) select(result.added[result.added.length - 1]);
    for (const preset of result.cameras) send(preset === "fit" ? { kind: "fit" } : { kind: "preset", preset });
    setApplied(true);
    try {
      setReports(await Promise.all(result.outliers.map((o) => datasetApi.outliers(o.dataset_id, o.variable, o.component))));
    } catch (e) {
      setError(e);
    }
  };

  const describe = (action: AssistantAction): string => {
    const file = "dataset_id" in action ? (datasets.find((d) => d.id === action.dataset_id)?.filename ?? "?") : "";
    switch (action.type) {
      case "add_dataset":
      case "set_display":
        return t(`assistant.action.${action.type}`, { file, variable: action.variable ?? "—", colors: action.color_map ?? "—" });
      case "add_analysis":
        return t("assistant.action.add_analysis", { kind: t(`analysis.${action.params.kind}` as MessageKey), file, settings: settingsText(action.params), variable: action.variable ?? "—" });
      case "set_view":
        return t("assistant.action.set_view", {
          changes: [
            action.background ? `${t("viewport.background")} ${action.background}` : null,
            action.grid === null || action.grid === undefined ? null : `${t("viewport.grid")} ${t(action.grid ? "common.on" : "common.off")}`,
            action.axes === null || action.axes === undefined ? null : `${t("viewport.axes")} ${t(action.axes ? "common.on" : "common.off")}`,
          ]
            .filter(Boolean)
            .join(", "),
        });
      case "camera":
        return t("assistant.action.camera", { view: t(`viewport.${action.preset}` as MessageKey) });
      case "style":
        return t("assistant.action.style", { name: t(`presets.style.${action.name}` as MessageKey) });
      case "outliers":
        return t("assistant.action.outliers", { variable: action.variable, file });
    }
  };

  return (
    <div className="flex flex-col gap-2 p-2 text-[12px]">
      <Notice tone="info">{t("assistant.rulesOnly")}</Notice>
      <form
        className="flex flex-col gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(text);
        }}
      >
        <textarea
          className="min-h-16 w-full rounded border border-line bg-bg p-2 text-[12px]"
          maxLength={500}
          value={text}
          placeholder={t("assistant.placeholder")}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void ask(text);
            }
          }}
        />
        <Button variant="primary" type="submit" disabled={busy || !text.trim()} className="self-end">
          {t("assistant.understand")}
        </Button>
      </form>
      <div className="flex flex-wrap gap-1">
        {EXAMPLES.map((key) => (
          <button
            key={key}
            className="rounded border border-line px-1.5 py-0.5 text-[11px] text-muted hover:text-ink"
            onClick={() => {
              setText(t(key));
              void ask(t(key));
            }}
          >
            {t(key)}
          </button>
        ))}
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {plan ? (
        <div className="flex flex-col gap-1 rounded border border-line p-2">
          <div className="flex items-center gap-1">
            <span className="font-medium">{t("assistant.plan")}</span>
            <Badge>{t("assistant.planner.rules")}</Badge>
          </div>
          {plan.actions.length === 0 ? <p className="text-muted">{t("assistant.noActions")}</p> : null}
          <ol className="list-decimal pl-4">
            {plan.actions.map((action, i) => (
              <li key={i}>{describe(action)}</li>
            ))}
          </ol>
          {plan.notes.map((note, i) => (
            <Notice key={i} tone={note.code === "assistant.unsupported" || note.code === "assistant.not_implemented" ? "warning" : "info"}>
              {t(note.code as MessageKey, { ...note.params, feature: note.params.feature ? t(`assistant.feature.${note.params.feature}` as MessageKey) : "" })}
            </Notice>
          ))}
          {plan.actions.length ? (
            <div className="flex gap-2">
              <Button variant="primary" disabled={applied} onClick={() => void apply()}>
                {applied ? t("assistant.applied") : t("assistant.apply")}
              </Button>
              <span className="self-center text-[11px] text-muted">{t("assistant.undoHint")}</span>
            </div>
          ) : null}
        </div>
      ) : null}
      {reports.map((r) => (
        <div key={`${r.dataset_id}:${r.variable}`} className="rounded border border-line p-2">
          <div className="mb-1 font-medium">{t("assistant.outliers.title", { variable: r.variable })}</div>
          <KeyValues
            rows={[
              [t("assistant.outliers.values"), `${r.values} · ${r.finite} / ${r.count}`],
              ["Q1 / Q3", `${formatNumber(r.q1)} / ${formatNumber(r.q3)}`],
              [t("assistant.outliers.fences"), `${formatNumber(r.lower)} – ${formatNumber(r.upper)}`],
              [t("assistant.outliers.outside"), t("assistant.outliers.counts", { below: r.below, above: r.above })],
              ["|z| > 3", String(r.z_count)],
              ["NaN / ∞", `${r.nan} / ${r.inf}`],
              [t("report.method"), r.method],
            ]}
          />
          <p className="mt-1 text-[11px] text-muted">{t("assistant.outliers.note")}</p>
        </div>
      ))}
    </div>
  );
}
