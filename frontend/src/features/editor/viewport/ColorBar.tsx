"use client";

import { useI18n } from "@/i18n/I18nProvider";
import { cssGradient } from "@/lib/colormaps";
import type { Dataset, Scene } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { findObject, inherited } from "../state/sceneOps";
import { boundVariable, effectiveComponent } from "./colorRange";
import { useViewport } from "./viewportStore";

/** 색 막대: 고른 물체(없으면 색이 칠해진 첫 물체)의 변수 · 단위 · 범위. */
export function ColorBar({ scene, selectedId, datasets }: { scene: Scene; selectedId: string | null; datasets: Dataset[] }) {
  const { t } = useI18n();
  const colors = useViewport((s) => s.colors);
  const selected = findObject(scene, selectedId);
  const candidate =
    selected && colors[selected.id]
      ? selected
      : scene.objects.find((o) => colors[o.id] && !inherited(scene, o.id, "hidden"));
  if (!candidate?.data) return null;
  const info = colors[candidate.id];
  const dataset = datasets.find((d) => d.id === candidate.data!.dataset_id);
  const chosen = boundVariable(dataset, candidate.data);
  if (!info || !chosen) return null;
  const component = effectiveComponent(chosen.meta, candidate.data);
  const componentLabel =
    component === "magnitude" ? ` |${chosen.meta.name}|` : component === null ? "" : ` [${component}]`;

  return (
    <div className="pointer-events-none absolute top-3 right-3 flex w-40 flex-col gap-1 rounded border border-line bg-panel/90 p-2 text-[11px]">
      <div className="truncate font-medium" title={chosen.meta.name}>
        {chosen.meta.name}
        {componentLabel}
        {chosen.meta.unit ? <span className="text-muted"> ({chosen.meta.unit})</span> : <span className="text-warn"> · {t("inspector.noUnit")}</span>}
      </div>
      <div className="flex gap-2">
        <div className="h-28 w-3 rounded-sm border border-line" style={{ background: cssGradient(candidate.data.color_map) }} />
        <div className="num flex flex-col justify-between">
          <span>{formatNumber(info.max)}</span>
          <span>{formatNumber((info.min + info.max) / 2)}</span>
          <span>{formatNumber(info.min)}</span>
        </div>
      </div>
      {candidate.data.range.mode === "custom" ? <div className="text-muted">{t("colorbar.custom")}</div> : null}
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
