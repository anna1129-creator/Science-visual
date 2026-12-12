"use client";

import { Badge, Field, KeyValues, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { ComposedStructure, SceneObject } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { Section } from "../../../inspector/sections";
import { useEditor } from "../../../state/store";
import { useChiralBuild } from "../build";
import { useChiralCatalog } from "../catalog";
import { asComposed } from "./edit";
import { PartRow } from "./PartRow";
import { withShared } from "./share";
import { ValueRow } from "./ValueRow";

/** 부품 조립 구조: 논문에서 온 값(근거 · 쪽 · 문장)과 부품마다 색 · 물질 · 모양을 고친다. */
export function ComposedSection({ object }: { object: SceneObject }) {
  const { t, tCode } = useI18n();
  const { catalog } = useChiralCatalog();
  const shape = object.shape!;
  const structure = asComposed(shape.chiral)!;
  const { build, error, loading } = useChiralBuild(shape.chiral);
  const edit = useEditor((s) => s.edit);
  const change = (next: ComposedStructure) => edit((scene) => withShared(scene, object.id, next));
  const looks = new Map((build?.parts ?? []).map((p) => [p.role.replace(/^part:/, ""), p]));

  return (
    <Section title={structure.name || t("chiral.model.composed")}>
      <p className="text-[11px] text-muted">{t("chiral.about.composed")}</p>
      {catalog?.composed_examples?.length ? (
        <Field label={t("composed.examples")}>
          <Select value="" onChange={(e) => {
            const found = catalog.composed_examples?.find((x) => x.id === e.target.value);
            if (found) change({ ...found.structure, name: tCode("composed.example", found.id) });
          }}>
            <option value="">{t("composed.examplesChoose")}</option>
            {catalog.composed_examples.map((x) => <option key={x.id} value={x.id}>{tCode("composed.example", x.id)}</option>)}
          </Select>
        </Field>
      ) : null}

      {error ? <Notice tone="error">{t("composed.buildFailed")}</Notice> : null}
      {loading ? <p className="text-[11px] text-muted" aria-live="polite">{t("chiral.building")}</p> : null}
      {build?.issues.map((issue, i) => (
        <Notice key={`${issue.code}-${i}`} tone={issue.level === "error" ? "error" : "warning"}>
          {tCode("issue", issue.code, { ...issue.params, reason: issue.params.reason ? tCode("composed.reason", String(issue.params.reason)) : "" })}
        </Notice>
      ))}

      {structure.values.length ? (
        <>
          <div className="mt-1 flex items-center gap-2 font-semibold">{t("composed.values")} <Badge>{structure.values.length}</Badge></div>
          <p className="text-[11px] text-muted">{t("composed.valuesHelp")}</p>
          {structure.values.map((v) => <ValueRow key={v.name} structure={structure} value={v} onChange={change} />)}
        </>
      ) : null}

      <div className="mt-1 flex items-center gap-2 font-semibold">{t("composed.parts")} <Badge>{structure.parts.length}</Badge></div>
      {structure.parts.map((p) => <PartRow key={p.id} structure={structure} part={p} look={looks.get(p.id)} onChange={change} />)}

      <Field label={t("chiral.field.handedness")}>
        <Select value={structure.handedness} onChange={(e) => change({ ...structure, handedness: e.target.value as "right" | "left" })}>
          <option value="right">{t("chiral.choice.handedness.right")}</option>
          <option value="left">{t("chiral.choice.handedness.left")}</option>
        </Select>
      </Field>
      <p className="text-[11px] text-muted">{t("chiral.handNote.composed")}</p>

      {build ? (
        <details className="text-[11px]">
          <summary className="cursor-pointer text-muted">{t("composed.sizes")}</summary>
          <KeyValues rows={build.derived.map((d) => [`${d.label ? `${d.label} · ` : ""}${tCode("chiral.derived", d.name)}`, `${formatNumber(d.value, 5)}${d.unit ? ` ${d.unit}` : ""}`])} />
        </details>
      ) : null}
    </Section>
  );
}
