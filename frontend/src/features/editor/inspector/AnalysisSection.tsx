"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Field, KeyValues, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { AnalysisParams, Component, Dataset, Derivation, SceneObject, SeedSpec, Vec3 } from "@/lib/api/types";
import { formatNumber, parseFinite } from "@/lib/format";
import { diagonal, range, variableChoices } from "../analysis/analysisDefaults";
import { checkParams } from "../analysis/checkParams";
import { NumberField } from "./NumberField";
import { Section, Vec3Field } from "./sections";

const STATUS_TONE = { processing: "info", ready: "ok", failed: "err", cancelled: "muted" } as const;

interface Props {
  object: SceneObject;
  dataset: Dataset | undefined;
  derivation: Derivation | null;
  error: unknown;
  patch: (p: Partial<SceneObject>) => void;
}

/** 계산 설정. 고친 뒤 '적용'해야 다시 계산한다(화면 설정과 나눔). */
export function AnalysisSection({ object, dataset, derivation, error, patch }: Props) {
  const { t, tCode, tError } = useI18n();
  const analysis = object.analysis!;
  const [draft, setDraft] = useState<AnalysisParams>(analysis.params);
  const key = JSON.stringify(analysis.params);
  useEffect(() => setDraft(analysis.params), [key]); // eslint-disable-line react-hooks/exhaustive-deps

  const changed = JSON.stringify(draft) !== key;
  const problem = checkParams(draft);
  const apply = () => {
    const before = "variable" in analysis.params ? analysis.params.variable : "vector" in analysis.params ? analysis.params.vector : null;
    const after = "variable" in draft ? draft.variable : "vector" in draft ? draft.vector : null;
    const data = object.data && before && after && object.data.variable === before ? { ...object.data, variable: after } : object.data;
    patch({ analysis: { ...analysis, params: draft }, data });
  };

  return (
    <Section title={`${t("inspector.computation")} · ${t(`analysis.${analysis.params.kind}` as MessageKey)}`}>
      <KeyValues rows={[[t("inspector.dataset"), dataset?.filename ?? "—"]]} />
      <div className="flex flex-wrap items-center gap-2">
        {derivation ? <Badge tone={STATUS_TONE[derivation.status]}>{t(`analysis.status.${derivation.status}` as MessageKey)}</Badge> : <Badge tone="info">{t("analysis.status.processing")}</Badge>}
        {derivation?.display ? (
          <span className="num text-[11px] text-muted">{t(`analysis.result.${derivation.display.kind}` as MessageKey, resultCounts(derivation))}</span>
        ) : null}
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {derivation?.error ? <Notice tone="error">{tCode("issue", derivation.error.code, derivation.error.params)}</Notice> : null}
      {(derivation?.issues ?? []).map((issue, i) => (
        <Notice key={i} tone={issue.level === "error" ? "error" : issue.level === "warning" ? "warning" : "info"}>
          {tCode("issue", issue.code, issue.params)}
        </Notice>
      ))}
      {dataset ? <ParamsForm draft={draft} setDraft={setDraft} dataset={dataset} /> : null}
      {problem ? <span className="text-[11px] text-err">{t(problem)}</span> : null}
      <div className="flex gap-2">
        <Button variant="primary" disabled={!changed || Boolean(problem)} onClick={apply}>
          {t("analysis.apply")}
        </Button>
        <Button disabled={!changed} onClick={() => setDraft(analysis.params)}>
          {t("common.cancel")}
        </Button>
      </div>
      <p className="text-[11px] text-muted">{t("analysis.applyNote")}</p>
      {derivation?.display?.method ? (
        <details>
          <summary className="cursor-pointer text-[11px] text-muted">{t("report.method")}</summary>
          <KeyValues rows={Object.entries(derivation.display.method).map(([k, v]) => [k, <code key={k} className="text-[11px] break-all">{typeof v === "string" ? v : JSON.stringify(v)}</code>])} />
        </details>
      ) : null}
    </Section>
  );
}

function resultCounts(derivation: Derivation) {
  const d = derivation.display!;
  return { triangles: d.triangle_count, segments: d.segment_count, glyphs: d.glyph_count, points: d.point_count, total: d.points_total };
}

/** 성분 고르기. */
function ComponentField({ components, value, onChange }: { components: number; value: Component; onChange: (c: Component) => void }) {
  const { t } = useI18n();
  if (components <= 1) return null;
  return (
    <Field label={t("inspector.component")}>
      <Select value={String(value ?? "magnitude")} onChange={(e) => onChange(e.target.value === "magnitude" ? null : Number(e.target.value))}>
        <option value="magnitude">{t("inspector.magnitude")}</option>
        {Array.from({ length: components }, (_, i) => (
          <option key={i} value={i}>
            {t("inspector.componentN", { n: i })}
          </option>
        ))}
      </Select>
    </Field>
  );
}

/** 계산 종류별 입력 칸. */
function ParamsForm({ draft, setDraft, dataset }: { draft: AnalysisParams; setDraft: (p: AnalysisParams) => void; dataset: Dataset }) {
  const { t } = useI18n();
  const choices = variableChoices(draft.kind, dataset);
  const bounds = dataset.meta?.bounds ?? null;
  const extent = diagonal(bounds) * 2;
  const pick = (current: string, onChange: (key: string) => void) => (
    <Field label={draft.kind === "streamlines" || draft.kind === "glyphs" ? t("analysis.vector") : t("inspector.variable")}>
      <Select value={current} onChange={(e) => onChange(e.target.value)}>
        {choices.map((v) => (
          <option key={v.key} value={v.key}>
            {v.name} ({t(v.association === "point" ? "inspector.point" : "inspector.cell")}
            {v.components > 1 ? ` · ${v.components}` : ""})
          </option>
        ))}
      </Select>
    </Field>
  );
  const variable = (key: string) => choices.find((v) => v.key === key);

  switch (draft.kind) {
    case "threshold": {
      const v = variable(draft.variable);
      const [low, high] = v ? range(v) : [0, 1];
      return (
        <>
          {pick(draft.variable, (key) => {
            const next = variable(key);
            const [a, b] = next ? range(next) : [0, 1];
            setDraft({ ...draft, variable: key, component: null, lower: a, upper: b });
          })}
          {v ? <ComponentField components={v.components} value={draft.component} onChange={(component) => setDraft({ ...draft, component })} /> : null}
          <NumberField label={t("analysis.lower")} value={draft.lower} min={low} max={high} onCommit={(lower) => setDraft({ ...draft, lower })} />
          <NumberField label={t("analysis.upper")} value={draft.upper} min={low} max={high} onCommit={(upper) => setDraft({ ...draft, upper })} />
        </>
      );
    }
    case "contour": {
      const v = variable(draft.variable);
      return (
        <>
          {pick(draft.variable, (key) => setDraft({ ...draft, variable: key, component: null }))}
          {v ? <ComponentField components={v.components} value={draft.component} onChange={(component) => setDraft({ ...draft, component })} /> : null}
          <ValuesField values={draft.values} onChange={(values) => setDraft({ ...draft, values })} />
          {v ? <p className="num text-[11px] text-muted">{t("analysis.dataRange", { min: formatNumber(range(v)[0]), max: formatNumber(range(v)[1]) })}</p> : null}
        </>
      );
    }
    case "slice":
      return (
        <>
          <Vec3Field label={t("analysis.origin")} value={draft.origin} min={-extent} max={extent} onCommit={(origin) => setDraft({ ...draft, origin })} />
          <div className="flex gap-1">
            {(["x", "y", "z"] as const).map((axis, i) => (
              <Button key={axis} onClick={() => setDraft({ ...draft, normal: [0, 1, 2].map((j) => (j === i ? 1 : 0)) as Vec3 })}>
                {t("analysis.normalAxis", { axis: axis.toUpperCase() })}
              </Button>
            ))}
          </div>
          <Vec3Field label={t("analysis.normal")} value={draft.normal} min={-1} max={1} step={0.01} onCommit={(normal) => setDraft({ ...draft, normal })} />
        </>
      );
    case "streamlines":
      return (
        <>
          {pick(draft.vector, (vector) => setDraft({ ...draft, vector }))}
          <SeedFields seed={draft.seed} extent={extent} onChange={(seed) => setDraft({ ...draft, seed })} />
          <Field label={t("analysis.direction")}>
            <Select value={draft.direction} onChange={(e) => setDraft({ ...draft, direction: e.target.value as typeof draft.direction })}>
              <option value="both">{t("analysis.direction.both")}</option>
              <option value="forward">{t("analysis.direction.forward")}</option>
              <option value="backward">{t("analysis.direction.backward")}</option>
            </Select>
          </Field>
          <Field label={t("analysis.integrator")}>
            <Select value={draft.integrator} onChange={(e) => setDraft({ ...draft, integrator: e.target.value as typeof draft.integrator })}>
              <option value="rk2">RK2</option>
              <option value="rk4">RK4</option>
              <option value="rk45">RK45 ({t("analysis.adaptive")})</option>
            </Select>
          </Field>
          <Field label={t("analysis.maxLength")}>
            <Select value={draft.max_length === null ? "auto" : "custom"} onChange={(e) => setDraft({ ...draft, max_length: e.target.value === "auto" ? null : diagonal(bounds) })}>
              <option value="auto">{t("analysis.maxLengthAuto")}</option>
              <option value="custom">{t("inspector.rangeCustom")}</option>
            </Select>
          </Field>
          {draft.max_length !== null ? (
            <NumberField label={t("analysis.maxLength")} value={draft.max_length} min={0} max={extent} check={(v) => (v > 0 ? null : "inspector.invalidNumber")} onCommit={(max_length) => setDraft({ ...draft, max_length })} />
          ) : null}
        </>
      );
    case "glyphs":
      return (
        <>
          {pick(draft.vector, (vector) => setDraft({ ...draft, vector }))}
          <NumberField
            label={t("analysis.maxCount")}
            value={draft.max_count}
            min={1}
            max={20000}
            step={1}
            check={(v) => (Number.isInteger(v) && v >= 1 && v <= 50000 ? null : "inspector.invalidNumber")}
            onCommit={(max_count) => setDraft({ ...draft, max_count })}
          />
        </>
      );
    case "volume": {
      const v = variable(draft.variable);
      return (
        <>
          {pick(draft.variable, (key) => setDraft({ ...draft, variable: key, component: null }))}
          {v ? <ComponentField components={v.components} value={draft.component} onChange={(component) => setDraft({ ...draft, component })} /> : null}
        </>
      );
    }
  }
}

/** 등값 여러 개(쉼표로). */
function ValuesField({ values, onChange }: { values: number[]; onChange: (v: number[]) => void }) {
  const { t } = useI18n();
  const [text, setText] = useState(values.join(", "));
  const [bad, setBad] = useState(false);
  useEffect(() => setText(values.join(", ")), [values.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  const commit = () => {
    const parts = text.split(/[,\s]+/).filter(Boolean).map(parseFinite);
    if (!parts.length || parts.some((p) => p === null)) {
      setBad(true);
      return;
    }
    setBad(false);
    onChange(parts as number[]);
  };
  return (
    <Field label={t("analysis.isovalues")} hint={bad ? <span className="text-err">{t("inspector.invalidNumber")}</span> : t("analysis.isovaluesHint")}>
      <TextInput className="num" value={text} onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} />
    </Field>
  );
}

/** 유선 시작점. */
function SeedFields({ seed, extent, onChange }: { seed: SeedSpec; extent: number; onChange: (s: SeedSpec) => void }) {
  const { t } = useI18n();
  const count = (
    <NumberField
      label={t("analysis.seedCount")}
      value={seed.count}
      min={1}
      max={500}
      step={1}
      check={(v) => (Number.isInteger(v) && v >= 1 && v <= 2000 ? null : "inspector.invalidNumber")}
      onCommit={(c) => onChange({ ...seed, count: c })}
    />
  );
  return (
    <>
      <Field label={t("analysis.seed")}>
        <Select
          value={seed.kind}
          onChange={(e) =>
            onChange(
              e.target.value === "sphere"
                ? { kind: "sphere", center: seed.kind === "sphere" ? seed.center : seed.start, radius: extent / 40, count: seed.count }
                : { kind: "line", start: seed.kind === "line" ? seed.start : seed.center, end: seed.kind === "line" ? seed.end : seed.center.map((c, i) => (i === 1 ? c + extent / 10 : c)) as Vec3, count: seed.count },
            )
          }
        >
          <option value="sphere">{t("analysis.seed.sphere")}</option>
          <option value="line">{t("analysis.seed.line")}</option>
        </Select>
      </Field>
      {seed.kind === "sphere" ? (
        <>
          <Vec3Field label={t("analysis.center")} value={seed.center} min={-extent} max={extent} onCommit={(center) => onChange({ ...seed, center })} />
          <NumberField label={t("analysis.radius")} value={seed.radius} min={0} max={extent / 2} check={(v) => (v > 0 ? null : "inspector.invalidNumber")} onCommit={(radius) => onChange({ ...seed, radius })} />
        </>
      ) : (
        <>
          <Vec3Field label={t("analysis.start")} value={seed.start} min={-extent} max={extent} onCommit={(start) => onChange({ ...seed, start })} />
          <Vec3Field label={t("analysis.end")} value={seed.end} min={-extent} max={extent} onCommit={(end) => onChange({ ...seed, end })} />
        </>
      )}
      {count}
      {seed.kind === "sphere" ? <p className="text-[11px] text-muted">{t("analysis.seedNote")}</p> : null}
    </>
  );
}
