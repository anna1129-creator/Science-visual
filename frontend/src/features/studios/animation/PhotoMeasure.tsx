"use client";

import { useState } from "react";
import { Badge, Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { ChiralSource, SceneObject } from "@/lib/api/types";
import { AiTaskButton } from "@/features/costs/AiTaskButton";
import { editorGate } from "@/features/costs/policyGate";
import { checkValue, modelInfo, useChiralCatalog } from "@/features/editor/chirality/structures/catalog";
import { useEditor } from "@/features/editor/state/store";

type Measurement = { name: string; value: number | null; unit: string; uncertainty: string; method: string };

/**
 * 논문 사진(TEM · SEM 등) → AI 가 축척 막대로 크기를 잰다 → 고른 구조 모형의 칸에 넣는다.
 * 모양은 앱의 모형이 만들고 AI 는 크기만 잰다. 넣은 값의 출처는 '그림에서 잰 값(추정)' + 방법 · 오차로 남는다.
 */
export function PhotoMeasure({ object, patch }: { object: SceneObject; patch: (p: Partial<SceneObject>) => void }) {
  const { t } = useI18n();
  const projectId = useEditor((s) => s.projectId);
  const { catalog } = useChiralCatalog();
  const [image, setImage] = useState<File | null>(null);
  const [result, setResult] = useState<Measurement[] | null>(null);
  const shape = object.shape;
  if (!projectId || shape?.kind !== "chiral" || !shape.chiral || shape.chiral.model === "composed") return null;
  const structure = shape.chiral;
  const info = modelInfo(catalog, structure.model);
  const fields = (info?.fields ?? []).filter((f) => f.type === "number" && f.unit);

  const apply = (m: Measurement) => {
    const field = fields.find((f) => f.name === m.name);
    if (!field || m.value === null || checkValue(field, m.value)) return;
    const source: ChiralSource = {
      kind: "estimate", value: m.value, label: image?.name ?? null, page: null, quote: null,
      note: `${t("photo.sourceNote")} · ${m.method} · ±${m.uncertainty}`.slice(0, 500),
    };
    patch({ shape: { ...shape, chiral: { ...structure, [m.name]: m.value }, sources: { ...(shape.sources ?? {}), [m.name]: source } } });
  };

  return (
    <details className="mx-2 rounded border border-line p-1.5">
      <summary className="cursor-pointer text-[12px] font-medium">{t("photo.title")}</summary>
      <div className="mt-1 flex flex-col gap-1 text-[11px]">
        <p className="text-muted">{t("photo.about")}</p>
        <input type="file" accept="image/png,image/jpeg" onChange={(e) => { setImage(e.target.files?.[0] ?? null); setResult(null); }} />
        <AiTaskButton projectId={async () => projectId} task="figure_analysis" label={t("photo.measure")} image={image} disabled={!image}
          payload={{ model: structure.model, measure: fields.map((f) => ({ name: f.name, unit: f.unit })) , note: "Measure only these features, in the given units, using the scale bar." }}
          gateFor={() => editorGate("ai_text_assist")} onResult={(r) => setResult((r.measurements as Measurement[]) ?? [])} />
        {result ? (
          result.length === 0 ? <p className="text-muted">{t("photo.none")}</p> : result.map((m, i) => {
            const field = fields.find((f) => f.name === m.name);
            const bad = !field || m.value === null || Boolean(field && m.value !== null && checkValue(field, m.value));
            return (
              <div key={i} className="flex flex-wrap items-center gap-1 border-t border-line pt-1">
                <b>{m.name}</b>
                <span className="num">{m.value === null ? "—" : `${m.value} ${m.unit}`}</span>
                {m.uncertainty ? <span className="text-muted">± {m.uncertainty}</span> : null}
                <Badge tone="warn">{t("photo.estimate")}</Badge>
                <span className="w-full text-muted">{m.method}</span>
                <Button disabled={bad} onClick={() => apply(m)}>{field ? t("dv.apply") : t("photo.noField")}</Button>
              </div>
            );
          })
        ) : null}
      </div>
    </details>
  );
}
