"use client";

import { useState } from "react";
import { Badge, Field, KeyValues, Notice, Select, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { ChiralField, ChiralModelInfo, ChiralSource, ChiralStructure, ChiralValue, SceneObject } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { NumberField } from "../../inspector/NumberField";
import { Section } from "../../inspector/sections";
import { useChiralBuild } from "./build";
import { applyPreset, checkValue, lookFor, materialAfterChange, modelInfo, sliderRange, sourceState, useChiralCatalog } from "./catalog";
import { ComposedSection } from "./composed/ComposedSection";
import { asComposed } from "./composed/edit";
import { PaperReader } from "./PaperReader";
import { SourceEditor } from "./SourceEditor";

type Patch = (patch: Partial<SceneObject>) => void;

const UNIT_TEXT: Record<string, string> = { deg: "°", "nm³": "nm³", "nm²": "nm²" };

/** 단위 표시. 바퀴 · 파장은 말로, 나머지는 기호 그대로. */
function useUnit() {
  const { t } = useI18n();
  return (unit: string | null | undefined) => {
    if (!unit) return "";
    if (unit === "turn") return t("chiral.unit.turn");
    if (unit === "wavelength") return t("chiral.unit.wavelength");
    if (unit === "half_edge") return t("chiral.unit.half_edge");
    return UNIT_TEXT[unit] ?? unit;
  };
}

function valueText(value: ChiralValue | null | undefined, unit: string): string {
  if (typeof value === "number") return `${formatNumber(value, 6)}${unit ? ` ${unit}` : ""}`;
  return String(value);
}

/** 구조 설정: 조립 구조면 값 · 부품 칸, 아니면 모형마다의 칸. */
export function ChiralStructureSection(props: { object: SceneObject; patch: Patch }) {
  return asComposed(props.object.shape?.chiral) ? <ComposedSection object={props.object} /> : <ModelSection {...props} />;
}

/** 카이랄 구조 설정: 견본 · 값(서버 범위 그대로 검사) · 값마다 출처 · 파생값 · 알림 · 만든 방법. */
function ModelSection({ object, patch }: { object: SceneObject; patch: Patch }) {
  const { t, tCode } = useI18n();
  const unitText = useUnit();
  const { catalog, error } = useChiralCatalog();
  const shape = object.shape!;
  const structure = shape.chiral!;
  const sources = shape.sources ?? {};
  const info = modelInfo(catalog, structure.model);
  const { build, error: buildError, loading } = useChiralBuild(structure);
  const [editing, setEditing] = useState<string | null>(null);

  if (!catalog || !info) {
    return (
      <Section title={t("chiral.title")}>
        {error ? <Notice tone="error">{t("chiral.catalogFailed")}</Notice> : <p className="text-[12px] text-muted">{t("common.loading")}</p>}
      </Section>
    );
  }

  const setStructure = (next: ChiralStructure, nextSources: Record<string, ChiralSource> = sources) =>
    patch({ shape: { ...shape, chiral: next, sources: nextSources }, material: materialAfterChange(object, structure, next) });
  const setValue = (name: string, value: ChiralValue) => setStructure({ ...structure, [name]: value });
  const setSource = (name: string, source: ChiralSource | null) => {
    const next = { ...sources };
    if (source) next[name] = source;
    else delete next[name];
    patch({ shape: { ...shape, sources: next } });
    setEditing(null);
  };
  const presets = catalog.presets.filter((p) => p.model === structure.model);
  const active = presets.find((p) => info.fields.every((f) => p.structure[f.name] === structure[f.name] || f.name === info.hand_field));
  const label = (field: ChiralField) => {
    const unit = unitText(field.unit);
    return `${tCode("chiral.field", field.name)}${unit ? ` (${unit})` : ""}`;
  };
  const differing = info.fields.filter((f) => sourceState(structure[f.name], sources[f.name]) === "differs");

  return (
    <Section title={`${t("chiral.title")} · ${tCode("chiral.model", structure.model)}`}>
      <div className="flex flex-wrap gap-1">
        <Badge tone="info">{t("chiral.unitNote")}</Badge>
        {info.conceptual ? <Badge tone="warn">{t("chiral.conceptual")}</Badge> : null}
        {info.approximate ? <Badge tone="warn">{t("chiral.approximate")}</Badge> : null}
      </div>
      <p className="text-[11px] text-muted">{tCode("chiral.about", structure.model)}</p>

      <Field label={t("chiral.preset")}>
        <Select
          value=""
          onChange={(e) => {
            const choice = e.target.value;
            if (choice === "__defaults") setStructure({ ...info.defaults, [info.hand_field]: structure[info.hand_field] }, {});
            const preset = presets.find((p) => p.id === choice);
            if (preset) {
              const applied = applyPreset(preset);
              patch({ shape: { ...shape, chiral: applied.chiral, sources: applied.sources }, material: lookFor(applied.chiral) });
            }
          }}
        >
          <option value="">{active ? `${t("chiral.presetActive")}: ${tCode("chiral.presetName", active.id)}` : t("chiral.presetChoose")}</option>
          {presets.map((p) => (
            <option key={p.id} value={p.id}>
              {tCode("chiral.presetName", p.id)}
            </option>
          ))}
          <option value="__defaults">{t("chiral.resetDefaults")}</option>
        </Select>
      </Field>
      {active ? <PresetNotes preset={active} /> : null}
      <PaperReader
        structure={structure}
        onApply={(name, value, source) => setStructure({ ...structure, [name]: value }, { ...sources, [name]: source })}
      />

      {info.fields.map((field) => (
        <FieldRow
          key={field.name}
          field={field}
          label={label(field)}
          unit={unitText(field.unit)}
          value={structure[field.name]}
          source={sources[field.name]}
          editing={editing === field.name}
          onEdit={() => setEditing(editing === field.name ? null : field.name)}
          onValue={(v) => setValue(field.name, v)}
          onSource={(s) => setSource(field.name, s)}
          onClose={() => setEditing(null)}
        />
      ))}
      {differing.length ? <Notice tone="warning">{t("chiral.differsSummary", { fields: differing.map((f) => tCode("chiral.field", f.name)).join(", ") })}</Notice> : null}
      {structure.model === "ciss_device" && structure.preferred_spin !== "unset" && !sources.preferred_spin ? (
        <Notice tone="warning">{t("chiral.spinNeedsSource")}</Notice>
      ) : null}

      <HandSummary structure={structure} info={info} measured={build?.measured_handedness ?? null} />

      {buildError ? <Notice tone="error">{t("chiral.buildFailed")}</Notice> : null}
      {loading && !build ? <p className="text-[11px] text-muted">{t("chiral.building")}</p> : null}
      {build ? (
        <>
          {build.issues.map((issue, i) => (
            <Notice key={`${issue.code}-${i}`} tone={issue.level === "error" ? "error" : issue.level === "warning" ? "warning" : "info"}>
              {tCode("issue", issue.code, formatParams(issue.params))}
            </Notice>
          ))}
          <KeyValues rows={build.derived.map((d) => [tCode("chiral.derived", d.name), valueText(d.value, unitText(d.unit))])} />
          <details className="text-[11px] text-muted">
            <summary className="cursor-pointer">{t("chiral.method")}</summary>
            <p className="mt-1 font-mono break-words">{build.method}</p>
          </details>
        </>
      ) : null}
    </Section>
  );
}

function formatParams(params: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(params).map(([k, v]) => [k, typeof v === "number" ? formatNumber(v, 4) : v]));
}

/** 칸 하나: 입력 + 출처 표시(누르면 출처 적기). */
function FieldRow({
  field,
  label,
  unit,
  value,
  source,
  editing,
  onEdit,
  onValue,
  onSource,
  onClose,
}: {
  field: ChiralField;
  label: string;
  unit: string;
  value: ChiralValue;
  source: ChiralSource | undefined;
  editing: boolean;
  onEdit: () => void;
  onValue: (value: ChiralValue) => void;
  onSource: (source: ChiralSource | null) => void;
  onClose: () => void;
}) {
  const { t, tCode } = useI18n();
  const state = sourceState(value, source);
  let control;
  if (field.type === "choice") {
    control = (
      <Field label={label}>
        <Select value={String(value)} onChange={(e) => onValue(e.target.value)}>
          {(field.choices ?? []).map((c) => (
            <option key={c} value={c}>
              {tCode(`chiral.choice.${field.name}`, c)}
            </option>
          ))}
        </Select>
      </Field>
    );
  } else if (field.type === "boolean") {
    control = <Toggle label={label} checked={Boolean(value)} onChange={onValue} />;
  } else {
    const range = sliderRange(field, Number(value));
    control = <NumberField label={label} value={Number(value)} min={range.min} max={range.max} step={range.step} check={(v) => checkValue(field, v)} onCommit={onValue} />;
  }
  const tone = state === "differs" ? "text-warn" : state === "match" ? "text-accent" : "text-muted";
  const mark =
    state === "none"
      ? t("chiral.source.none")
      : state === "differs"
        ? t("chiral.source.differs", { value: valueText(source!.value, unit) })
        : `${tCode("chiral.sourceKind", source!.kind)}${source!.page ? ` · p.${source!.page}` : ""}`;
  return (
    <div className="flex flex-col gap-0.5">
      {control}
      <button type="button" className={`self-end text-[10px] underline-offset-2 hover:underline ${tone}`} onClick={onEdit} title={source?.quote ?? undefined}>
        {mark}
      </button>
      {editing ? (
        <SourceEditor
          value={value}
          valueText={valueText(value, unit)}
          source={source}
          onSave={(s) => onSource(s)}
          onRemove={() => onSource(null)}
          onRestore={state === "differs" && source?.value !== undefined && source.value !== null ? () => onValue(source.value as ChiralValue) : null}
          onClose={onClose}
        />
      ) : null}
    </div>
  );
}

/** 견본의 인용 · 메모. */
function PresetNotes({ preset }: { preset: { reference: string; unstated: string[]; notes: { page: number; label: string; quote: string }[] } }) {
  const { t, tCode } = useI18n();
  return (
    <details className="rounded border border-line px-2 py-1 text-[11px]">
      <summary className="cursor-pointer text-muted">{t("chiral.presetSource", { reference: preset.reference })}</summary>
      {preset.unstated.length ? (
        <p className="mt-1 text-warn">
          {t("chiral.presetUnstated", { fields: preset.unstated.map((n) => tCode("chiral.field", n)).join(", ") })}
        </p>
      ) : null}
      {preset.notes.map((note, i) => (
        <blockquote key={i} className="mt-1 border-l-2 border-line pl-2 text-muted">
          “{note.quote}” <span className="whitespace-nowrap">— {note.label}, p.{note.page}</span>
        </blockquote>
      ))}
      <p className="mt-1 text-muted">{t("chiral.presetHint")}</p>
    </details>
  );
}

/** 손잡이 요약: 설정 · 모양에서 잰 방향 · 손잡이 뜻(모양마다 약속) · 원편광 두 관례. */
function HandSummary({ structure, info, measured }: { structure: ChiralStructure; info: ChiralModelInfo; measured: string | null }) {
  const { t, tCode } = useI18n();
  const hand = String(structure[info.hand_field]);
  return (
    <div className="flex flex-col gap-1 rounded border border-line px-2 py-1.5 text-[11px]">
      <p>{tCode("chiral.handNote", structure.model)}</p>
      {structure.model === "cpl_beam" ? (
        <ul className="list-disc pl-4 text-muted">
          <li>{t(hand === "positive" ? "chiral.cpl.receiverPositive" : "chiral.cpl.receiverNegative")}</li>
          <li>{t(hand === "positive" ? "chiral.cpl.sourcePositive" : "chiral.cpl.sourceNegative")}</li>
          <li>{t("chiral.cpl.snapshot", { hand: t(measured === "left" ? "chiral.choice.handedness.left" : "chiral.choice.handedness.right") })}</li>
        </ul>
      ) : measured ? (
        <p className={measured === hand ? "text-muted" : "text-err"}>
          {t(measured === hand ? "chiral.measuredSame" : "chiral.measuredDiffers", { hand: tCode("chiral.choice.handedness", measured) })}
        </p>
      ) : null}
    </div>
  );
}
