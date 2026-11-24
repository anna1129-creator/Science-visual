"use client";

import { useI18n } from "@/i18n/I18nProvider";
import { cssGradient } from "@/lib/colormaps";
import type { Dataset, Scene, Series } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { findObject, inherited } from "../state/sceneOps";
import { effectiveComponent, resolveVariable } from "./colorRange";
import { useViewport } from "./viewportStore";

/** 색 막대: 고른 물체(없으면 색이 칠해진 첫 물체)의 변수 · 단위 · 범위. */
export function ColorBar({ scene, selectedId, datasets, series }: { scene: Scene; selectedId: string | null; datasets: Dataset[]; series: Series[] }) {
  const { t } = useI18n();
  const colors = useViewport((s) => s.colors);
  const analyses = useViewport((s) => s.analyses);
  const selected = findObject(scene, selectedId);
  const candidate =
    selected && colors[selected.id] ? selected : scene.objects.find((o) => colors[o.id] && !inherited(scene, o.id, "hidden"));
  if (!candidate?.data) return null;
  const info = colors[candidate.id];
  const dataset = datasets.find((d) => d.id === candidate.data!.dataset_id);
  const seriesOf = candidate.data.series_id ? series.find((s) => s.id === candidate.data!.series_id) : null;
  const variable = resolveVariable(candidate.data, dataset, analyses[candidate.id]?.derivation ?? null, seriesOf);
  if (!info || !variable) return null;
  const component = effectiveComponent(variable.components, candidate.data);
  const componentLabel = component === "magnitude" ? ` |${variable.name}|` : component === null ? "" : ` [${component}]`;

  return (
    <div className="pointer-events-none absolute top-3 right-3 flex w-40 flex-col gap-1 rounded border border-line bg-panel/90 p-2 text-[11px]">
      <div className="truncate font-medium" title={variable.name}>
        {variable.name}
        {componentLabel}
        {variable.unit ? <span className="text-muted"> ({variable.unit})</span> : <span className="text-warn"> · {t("inspector.noUnit")}</span>}
      </div>
      <div className="flex gap-2">
        <div className="h-28 w-3 rounded-sm border border-line" style={{ background: cssGradient(candidate.data.color_map) }} />
        <div className="num flex flex-col justify-between">
          <span>{formatNumber(info.max)}</span>
          <span>{formatNumber((info.min + info.max) / 2)}</span>
          <span>{formatNumber(info.min)}</span>
        </div>
      </div>
      <div className="text-muted">
        {candidate.data.range.mode === "custom" ? t("colorbar.custom") : t(`colorbar.source.${variable.statsSource}`)}
      </div>
      {info.nan > 0 ? (
        <div className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: "#808080" }} />
          <span>
            {t("colorbar.nan")} · <span className="num">{info.nan}</span>
          </span>
        </div>
      ) : null}
      {info.outside > 0 ? <div className="text-muted">{t("inspector.colorOutside", { count: info.outside })}</div> : null}
    </div>
  );
}
