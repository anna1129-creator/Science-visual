"use client";

import { useState } from "react";
import { Badge, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { ChiralModel, ChiralSource, SceneObject } from "@/lib/api/types";
import { AiTaskButton } from "@/features/costs/AiTaskButton";
import { editorGate } from "@/features/costs/policyGate";
import { checkValue, lookFor, modelInfo, useChiralCatalog } from "@/features/editor/chirality/structures/catalog";
import { chiralObject } from "@/features/editor/state/defaults";

type Measurement = { name: string; value: number | null; unit: string; uncertainty: string; method: string };

/**
 * 사진으로 모형 만들기: 사진(TEM · SEM 등) + 모형 종류 → AI 가 축척 막대로 그 모형의 크기 칸을 잰다 → 잰 값으로 모형을 만든다.
 * 모양은 앱의 모형이 만들고 AI 는 크기만 잰다. 못 잰 칸은 기본값(출처 없음), 잰 칸은 '그림에서 잰 값(추정)'.
 */
export function PhotoModel({ projectId, onCreate }: { projectId: number; onCreate: (obj: SceneObject) => void }) {
  const { t, tCode } = useI18n();
  const { catalog } = useChiralCatalog();
  const [image, setImage] = useState<File | null>(null);
  const [model, setModel] = useState<ChiralModel>("helicoid");
  const [report, setReport] = useState<{ used: Measurement[]; skipped: Measurement[] } | null>(null);
  const info = modelInfo(catalog, model);
  const fields = (info?.fields ?? []).filter((f) => f.type === "number" && f.unit);

  const build = (measurements: Measurement[]) => {
    if (!info) return;
    const values = { ...info.defaults };
    const sources: Record<string, ChiralSource> = {};
    const used: Measurement[] = [];
    const skipped: Measurement[] = [];
    for (const m of measurements) {
      const field = fields.find((f) => f.name === m.name);
      if (!field || m.value === null || checkValue(field, m.value)) {
        skipped.push(m);
        continue;
      }
      values[m.name] = m.value;
      sources[m.name] = { kind: "estimate", value: m.value, label: image?.name ?? null, page: null, quote: null,
        note: `${t("photo.sourceNote")} · ${m.method} · ±${m.uncertainty}`.slice(0, 500) };
      used.push(m);
    }
    setReport({ used, skipped });
    onCreate(chiralObject(values, sources, lookFor(values), `${tCode("chiral.model", model)} (${t("photoModel.fromPhoto")})`));
  };

  return (
    <div className="flex flex-col gap-1 text-[11px]">
      <p className="text-muted">{t("photoModel.about")}</p>
      <input type="file" accept="image/png,image/jpeg" onChange={(e) => { setImage(e.target.files?.[0] ?? null); setReport(null); }} />
      <label className="flex items-center gap-1">
        <span className="w-16 shrink-0 text-muted">{t("photoModel.model")}</span>
        <Select value={model} onChange={(e) => setModel(e.target.value as ChiralModel)}>
          {(catalog?.models ?? []).filter((m) => m.model !== "composed").map((m) => <option key={m.model} value={m.model}>{tCode("chiral.model", m.model)}</option>)}
        </Select>
      </label>
      <AiTaskButton projectId={async () => projectId} task="figure_analysis" label={t("photoModel.make")} image={image} disabled={!image || !info}
        payload={{ model, measure: fields.map((f) => ({ name: f.name, unit: f.unit })), note: "Measure only these features, in the given units, using the scale bar." }}
        gateFor={() => editorGate("ai_text_assist")} onResult={(r) => build((r.measurements as Measurement[]) ?? [])} />
      {report ? (
        <div className="flex flex-col gap-0.5">
          <div>{t("photoModel.result", { used: report.used.length, skipped: report.skipped.length })}</div>
          {report.used.map((m, i) => (
            <div key={`u${i}`}><b>{tCode("chiral.field", m.name)}</b> {m.value} {m.unit} <span className="text-muted">± {m.uncertainty}</span> <Badge tone="warn">{t("photo.estimate")}</Badge></div>
          ))}
          {report.skipped.length ? <div className="text-muted">{t("photoModel.skipped", { names: report.skipped.map((m) => m.name).join(", ") })}</div> : null}
        </div>
      ) : null}
    </div>
  );
}
