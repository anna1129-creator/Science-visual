"use client";

import { useState } from "react";
import { Field, KeyValues, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { COLOR_MAPS, type ColorMapName, type Dataset, type DataBinding, type SceneObject } from "@/lib/api/types";
import { cssGradient } from "@/lib/colormaps";
import { formatNumber } from "@/lib/format";
import { boundVariable, dataRange, effectiveComponent } from "../viewport/colorRange";
import { useViewport } from "../viewport/viewportStore";
import { NumberField } from "./NumberField";
import { Section } from "./sections";

/** 과학 데이터: 변수 · 성분 · 색 지도 · 범위 · 점 크기. 계산 설정과 화면 설정을 섞지 않는다. */
export function DataSection({ object, dataset, patch }: { object: SceneObject; dataset: Dataset | undefined; patch: (p: Partial<SceneObject>) => void }) {
  const { t } = useI18n();
  const binding = object.data!;
  const color = useViewport((s) => s.colors[object.id]);
  const [rangeError, setRangeError] = useState(false);
  const set = (next: Partial<DataBinding>) => patch({ data: { ...binding, ...next } });

  if (!dataset) return <Section title={t("inspector.data")}>{<Notice tone="error">{t("inspector.datasetMissing")}</Notice>}</Section>;
  const display = dataset.display;
  const chosen = boundVariable(dataset, binding);
  const component = chosen ? effectiveComponent(chosen.meta, binding) : null;
  const full = chosen ? dataRange(chosen.meta, component) : null;

  const setCustom = (min: number, max: number) => {
    if (!(min < max)) {
      setRangeError(true);
      return;
    }
    setRangeError(false);
    set({ range: { mode: "custom", min, max } });
  };

  return (
    <Section title={t("inspector.data")}>
      <KeyValues rows={[[t("inspector.dataset"), dataset.filename]]} />
      {!display || display.kind === "none" ? <Notice tone="warning">{t("inspector.notDisplayable")}</Notice> : null}
      {display ? (
        <>
          <Field label={t("inspector.variable")}>
            <Select
              value={binding.variable ?? ""}
              onChange={(e) => {
                const key = e.target.value || null;
                const v = display.variables.find((d) => d.key === key);
                set({ variable: key, component: v && v.components > 1 ? "magnitude" : null, range: { mode: "auto", min: null, max: null } });
              }}
            >
              <option value="">{t("inspector.solidColor")}</option>
              {display.variables.map((v) => (
                <option key={v.key} value={v.key}>
                  {v.name} ({t(v.association === "point" ? "inspector.point" : "inspector.cell")}
                  {v.components > 1 ? ` · ${v.components}` : ""})
                </option>
              ))}
            </Select>
          </Field>
          {chosen && chosen.meta.components > 1 ? (
            <Field label={t("inspector.component")}>
              <Select
                value={String(component)}
                onChange={(e) => set({ component: e.target.value === "magnitude" ? "magnitude" : Number(e.target.value), range: { mode: "auto", min: null, max: null } })}
              >
                <option value="magnitude">{t("inspector.magnitude")}</option>
                {Array.from({ length: chosen.meta.components }, (_, i) => (
                  <option key={i} value={i}>
                    {t("inspector.componentN", { n: i })}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          {chosen ? (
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
                  [t("inspector.unit"), chosen.meta.unit ?? <span className="text-warn">{t("inspector.noUnit")}</span>],
                  [t("inspector.dataMinMax"), <span className="num" key="r">{full ? `${formatNumber(full[0])} / ${formatNumber(full[1])}` : "—"}</span>],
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
          {display.kind === "points" ? (
            <NumberField label={t("inspector.pointSize")} value={binding.point_size} min={0.5} max={20} step={0.5} check={(v) => (v < 0.5 || v > 50 ? "inspector.invalidNumber" : null)} onCommit={(point_size) => set({ point_size })} />
          ) : null}
          <p className="text-[11px] text-muted">{t("inspector.precisionNote")}</p>
        </>
      ) : null}
    </Section>
  );
}
