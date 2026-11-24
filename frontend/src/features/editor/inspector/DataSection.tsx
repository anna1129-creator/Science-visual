"use client";

import { useState } from "react";
import { Field, KeyValues, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import {
  COLOR_MAPS,
  type ColorMapName,
  type DataBinding,
  type Dataset,
  type Derivation,
  type DisplayVariable,
  type SceneObject,
  type Series,
} from "@/lib/api/types";
import { cssGradient } from "@/lib/colormaps";
import { formatNumber } from "@/lib/format";
import { dataRange, effectiveComponent, resolveVariable } from "../viewport/colorRange";
import { useViewport } from "../viewport/viewportStore";
import { NumberField } from "./NumberField";
import { Section } from "./sections";

type Kind = "mesh" | "points" | "lines" | "glyphs" | "volume" | "molecule" | "bbox" | "none" | "empty" | null;

interface Props {
  object: SceneObject;
  dataset: Dataset | undefined;
  derivation: Derivation | null;
  series: Series | null;
  patch: (p: Partial<SceneObject>) => void;
}

/** 화면 설정(변수 · 성분 · 색 지도 · 범위 · 크기). 바꿔도 다시 계산하지 않는다. */
export function DataSection({ object, dataset, derivation, series, patch }: Props) {
  const { t } = useI18n();
  const binding = object.data!;
  const color = useViewport((s) => s.colors[object.id]);
  const [rangeError, setRangeError] = useState(false);
  const set = (next: Partial<DataBinding>) => patch({ data: { ...binding, ...next } });

  if (!dataset) return <Section title={t("inspector.data")}>{<Notice tone="error">{t("inspector.datasetMissing")}</Notice>}</Section>;
  const isAnalysis = object.type === "analysis";
  const kind: Kind = isAnalysis ? (derivation?.display?.kind ?? null) : (dataset.display?.kind ?? null);
  const choices: DisplayVariable[] = (isAnalysis ? derivation?.display?.variables : dataset.display?.variables) ?? [];
  const variable = resolveVariable(binding, dataset, isAnalysis ? derivation : null, series);
  const component = variable ? effectiveComponent(variable.components, binding) : null;
  const full = variable ? dataRange(variable.stats, component) : null;

  const setCustom = (min: number, max: number) => {
    if (!(min < max)) {
      setRangeError(true);
      return;
    }
    setRangeError(false);
    set({ range: { mode: "custom", min, max } });
  };

  return (
    <Section title={t("inspector.display")}>
      <KeyValues rows={[[t("inspector.dataset"), dataset.filename]]} />
      {!isAnalysis && (!dataset.display || dataset.display.kind === "none") ? <Notice tone="warning">{t("inspector.notDisplayable")}</Notice> : null}
      {choices.length || binding.variable ? (
        <Field label={t("inspector.variable")}>
          <Select
            value={binding.variable ?? ""}
            onChange={(e) => {
              const key = e.target.value || null;
              const v = choices.find((d) => d.key === key);
              set({ variable: key, component: v && v.components > 1 ? "magnitude" : null, range: { mode: "auto", min: null, max: null } });
            }}
          >
            <option value="">{t("inspector.solidColor")}</option>
            {choices.map((v) => (
              <option key={v.key} value={v.key}>
                {v.name} ({t(v.association === "point" ? "inspector.point" : "inspector.cell")}
                {v.components > 1 ? ` · ${v.components}` : ""})
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {variable && variable.components > 1 ? (
        <Field label={t("inspector.component")}>
          <Select
            value={String(component)}
            onChange={(e) => set({ component: e.target.value === "magnitude" ? "magnitude" : Number(e.target.value), range: { mode: "auto", min: null, max: null } })}
          >
            <option value="magnitude">{t("inspector.magnitude")}</option>
            {Array.from({ length: variable.components }, (_, i) => (
              <option key={i} value={i}>
                {t("inspector.componentN", { n: i })}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {variable ? (
        <>
          <Field label={t("inspector.colorMap")}>
            <Select value={binding.color_map} onChange={(e) => set({ color_map: e.target.value as ColorMapName })}>
              {COLOR_MAPS.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="h-2 rounded-sm" style={{ background: cssGradient(binding.color_map, "to right") }} />
          <KeyValues
            rows={[
              [t("inspector.unit"), variable.unit ?? <span className="text-warn">{t("inspector.noUnit")}</span>],
              [t("inspector.dataMinMax"), <span className="num" key="r">{full ? `${formatNumber(full[0])} / ${formatNumber(full[1])}` : "—"}</span>],
              [t("inspector.rangeSource"), t(`colorbar.source.${variable.statsSource}`)],
            ]}
          />
          <Field label={t("inspector.range")}>
            <Select
              value={binding.range.mode}
              onChange={(e) => {
                if (e.target.value === "auto") set({ range: { mode: "auto", min: null, max: null } });
                else if (full) setCustom(full[0], full[1] > full[0] ? full[1] : full[0] + 1);
              }}
            >
              <option value="auto">{t("inspector.rangeAuto")}</option>
              <option value="custom">{t("inspector.rangeCustom")}</option>
            </Select>
          </Field>
          {binding.range.mode === "custom" && binding.range.min !== null && binding.range.max !== null ? (
            <>
              <NumberField label={t("inspector.min")} value={binding.range.min} min={full?.[0] ?? 0} max={full?.[1] ?? 1} onCommit={(v) => setCustom(v, binding.range.max!)} />
              <NumberField label={t("inspector.max")} value={binding.range.max} min={full?.[0] ?? 0} max={full?.[1] ?? 1} onCommit={(v) => setCustom(binding.range.min!, v)} />
              {rangeError ? <span className="text-[11px] text-err">{t("inspector.rangeInvalid")}</span> : null}
            </>
          ) : null}
          {color && color.outside > 0 ? <p className="text-[11px] text-muted">{t("inspector.colorOutside", { count: color.outside })}</p> : null}
        </>
      ) : null}
      {kind === "points" ? (
        <NumberField label={t("inspector.pointSize")} value={binding.point_size} min={0.5} max={20} step={0.5} check={(v) => (v < 0.5 || v > 50 ? "inspector.invalidNumber" : null)} onCommit={(point_size) => set({ point_size })} />
      ) : null}
      {kind === "lines" ? (
        <NumberField label={t("inspector.lineWidth")} value={binding.line_width} min={0.5} max={10} step={0.5} check={(v) => (v < 0.5 || v > 20 ? "inspector.invalidNumber" : null)} onCommit={(line_width) => set({ line_width })} />
      ) : null}
      {kind === "glyphs" ? (
        <NumberField label={t("inspector.glyphScale")} value={binding.glyph_scale} min={0.1} max={10} step={0.1} check={(v) => (v <= 0 || v > 1000 ? "inspector.invalidNumber" : null)} onCommit={(glyph_scale) => set({ glyph_scale })} />
      ) : null}
      {kind === "volume" ? <p className="text-[11px] text-muted">{t("inspector.volumeNote")}</p> : null}
      <p className="text-[11px] text-muted">{t("inspector.precisionNote")}</p>
    </Section>
  );
}
