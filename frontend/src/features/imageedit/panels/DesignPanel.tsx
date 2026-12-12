"use client";

import { useMemo, useState } from "react";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { applyVariant, figurePalette, variantsFor, type Variant } from "../designs";
import { layerBox, unionBox, type Box } from "../geometry";
import { LayerShape } from "../LayerShape";
import { colorName } from "../naming";
import type { Calibration, Layer } from "../types";

const light = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b > 200;
};

/** 예시 칸 하나에 그리는 요소 수(수백 개를 골라도 느려지지 않게). */
const SHOWN = 150;

/** 예시 한 칸: 고른 요소들만, 바뀐 모양으로. */
function Tile({ layers, box, calibration, label, hint, on, onEnter, onLeave, onPick }: {
  layers: Layer[];
  box: Box;
  calibration: Calibration | null;
  label: string;
  hint?: string;
  on?: boolean;
  onEnter?: () => void;
  onLeave?: () => void;
  onPick?: () => void;
}) {
  const first = layers[0];
  const ink = first && "color" in first ? first.color : "#000000";
  const fill = first && "fill" in first ? first.fill : null;
  const dark = light(ink) && (!fill || light(fill));
  const pad = Math.max(box.w, box.h) * 0.12 + 4;
  return (
    <button type="button" onMouseEnter={onEnter} onMouseLeave={onLeave} onFocus={onEnter} onBlur={onLeave} onClick={onPick} title={hint ?? label}
      className={`flex flex-col overflow-hidden rounded border text-left ${on ? "border-accent ring-1 ring-accent" : "border-line hover:border-accent"}`}>
      <svg viewBox={`${box.x - pad} ${box.y - pad} ${box.w + pad * 2} ${box.h + pad * 2}`} className="h-20 w-full" preserveAspectRatio="xMidYMid meet"
        style={{ background: dark ? "#2b2f36" : "#ffffff" }} aria-hidden>
        {layers.slice(0, SHOWN).map((l) => <LayerShape key={l.id} layer={{ ...l, visible: true }} calibration={calibration} />)}
      </svg>
      <span className="truncate border-t border-line px-1.5 py-0.5 text-[11px]">{label}</span>
    </button>
  );
}

/**
 * 디자인 고르기: 캔버스에서 고른 요소(여러 개도)의 예시를 여러 개 보여 주고, 고르면 그 요소만 바뀐다.
 * 예시에 마우스를 올리면 그림 안에서 미리 보고, 마음에 드는 게 없으면 위 옵션 막대에서 직접 고친다.
 */
export function DesignPanel({ layers, selectedIds, calibration, onPreview, onApply }: {
  layers: Layer[];
  selectedIds: string[];
  calibration: Calibration | null;
  onPreview: (layers: Layer[] | null) => void;
  onApply: (layers: Layer[]) => void;
}) {
  const { t } = useI18n();
  const [seed, setSeed] = useState(0);
  const selected = useMemo(() => layers.filter((l) => selectedIds.includes(l.id) && !l.locked), [layers, selectedIds]);
  const palette = useMemo(() => figurePalette(layers), [layers]);
  const variants = useMemo(() => variantsFor(selected, palette, seed), [selected, palette, seed]);
  if (!selected.length) {
    return <p className="p-3 text-[12px] text-muted">{t("ds.empty")}</p>;
  }
  const boxOf = (ls: Layer[]) => unionBox(ls.map((l) => layerBox(l, calibration))) ?? { x: 0, y: 0, w: 10, h: 10 };
  // 색은 코드(#6fa8dc) 대신 부르는 이름으로, 코드는 마우스를 올리면
  const label = (v: Variant) => t(v.label as MessageKey, typeof v.params?.color === "string" ? { color: colorName(v.params.color, t) } : v.params);
  const hint = (v: Variant) => (typeof v.params?.color === "string" ? `${label(v)} (${v.params.color})` : label(v));
  const ids = selected.map((l) => l.id);
  return (
    <div className="flex flex-col gap-2 p-3 text-[12px]">
      <div>
        <div className="font-semibold">{t("ds.title", { count: selected.length })}</div>
        <p className="text-[11px] text-muted">{t("ds.help")}</p>
      </div>
      <div className="grid grid-cols-2 gap-1.5">
        <Tile layers={selected} box={boxOf(selected)} calibration={calibration} label={t("ds.current")} on />
        {variants.map((v) => {
          const changed = selected.map((l) => v.apply(l));
          return (
            <Tile key={v.key} layers={changed} box={boxOf(changed)} calibration={calibration} label={label(v)} hint={hint(v)}
              onEnter={() => onPreview(applyVariant(layers, ids, v))} onLeave={() => onPreview(null)}
              onPick={() => {
                onPreview(null);
                onApply(applyVariant(layers, ids, v));
              }} />
          );
        })}
      </div>
      {selected.some((l) => l.kind === "image") ? <p className="text-[11px] text-muted">{t("ds.imageHelp")}</p> : null}
      <button type="button" onClick={() => setSeed((s) => s + 1)} className="h-7 rounded border border-line text-muted hover:text-ink">{t("ds.more")}</button>
      <p className="text-[11px] text-muted">{t("ds.manual")}</p>
    </div>
  );
}
