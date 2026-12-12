"use client";

import { memo, useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { layerBox } from "../geometry";
import { LayerShape } from "../LayerShape";
import { colorName, layerTitle, mainColor } from "../naming";
import type { OrderHow } from "../pick";
import type { Calibration, Layer } from "../types";

const ROW = 26;
const ORDERS: { how: OrderHow; icon: string }[] = [{ how: "front", icon: "⤒" }, { how: "forward", icon: "↑" }, { how: "backward", icon: "↓" }, { how: "back", icon: "⤓" }];
const GROUPS = { all: null, text: ["text"], line: ["line", "arrow"], shape: ["path", "rect", "ellipse"], image: ["image", "inset", "scale_bar"] } as const;
type Filter = keyof typeof GROUPS;

/** 요소 하나의 작은 그림. 흰 요소도 보이게 바탕은 중간 회색. */
const Thumb = memo(function Thumb({ layer, calibration }: { layer: Layer; calibration: Calibration | null }) {
  const b = layerBox(layer, calibration);
  const side = Math.max(b.w, b.h, 1) * 1.15;
  return (
    <svg viewBox={`${b.x + b.w / 2 - side / 2} ${b.y + b.h / 2 - side / 2} ${side} ${side}`} className="h-5 w-5 shrink-0 rounded-sm bg-[#c9cdd3]" aria-hidden>
      <LayerShape layer={layer.visible ? layer : { ...layer, visible: true }} calibration={calibration} />
    </svg>
  );
});

/** 레이어 칸(늘 오른쪽 아래 같은 자리): 찾기 · 종류별로 보기 · 순서 · 보이기 · 잠금 · 이름(두 번 눌러 바꾸기). 위가 앞. 수천 개여도 보이는 줄만 그린다. */
export function LayersPanel({ layers, selectedIds, calibration, onPick, onLayer, onOrder }: {
  layers: Layer[];
  selectedIds: string[];
  calibration: Calibration | null;
  onPick: (id: string, additive: boolean) => void;
  onLayer: (layer: Layer) => void;
  onOrder: (how: OrderHow) => void;
}) {
  const { t } = useI18n();
  const [renaming, setRenaming] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [view, setView] = useState({ top: 0, height: 400 });
  const list = useRef<HTMLDivElement>(null);
  const clicked = useRef<string | null>(null);

  const rows = useMemo(() => {
    const kinds = GROUPS[filter] as readonly string[] | null;
    const q = query.trim().toLowerCase();
    const matches = (layer: Layer, title: string) => {
      const color = mainColor(layer); // 이름을 붙인 것 · 글자도 색으로 찾을 수 있게
      return `${title} ${color ? colorName(color, t) : ""}`.toLowerCase().includes(q);
    };
    return layers.map((layer) => ({ layer, title: layerTitle(layer, t) }))
      .filter(({ layer, title }) => (!kinds || kinds.includes(layer.kind)) && (!q || matches(layer, title))).reverse();
  }, [layers, filter, query, t]);
  const chosen = useMemo(() => new Set(selectedIds), [selectedIds]);

  useEffect(() => {
    const el = list.current;
    if (!el) return;
    const read = () => setView({ top: el.scrollTop, height: el.clientHeight });
    read();
    const watch = new ResizeObserver(read);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  // 찾거나 종류를 바꾸면 맨 위부터
  useEffect(() => { if (list.current) list.current.scrollTop = 0; }, [query, filter]);

  // 캔버스에서 고르면 그 줄이 보이게(목록에서 누른 것은 그대로)
  const first = selectedIds[0] ?? null;
  useEffect(() => {
    const el = list.current;
    if (!el || !first || clicked.current === first) return;
    const i = rows.findIndex((r) => r.layer.id === first);
    if (i < 0) return;
    if (i * ROW < el.scrollTop || (i + 1) * ROW > el.scrollTop + el.clientHeight) el.scrollTop = Math.max(0, i * ROW - el.clientHeight / 2);
  }, [first]); // eslint-disable-line react-hooks/exhaustive-deps

  const from = Math.max(0, Math.floor(view.top / ROW) - 4);
  const to = Math.min(rows.length, Math.ceil((view.top + view.height) / ROW) + 4);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-col gap-1 border-b border-line px-2 py-1.5">
        <div className="flex items-center gap-1" title={t("ie.layersHelp")}>
          <span className="text-[12px] font-semibold">{t("ie.layers")}</span>
          <span className="num text-[10px] text-muted">{rows.length === layers.length ? layers.length : `${rows.length} / ${layers.length}`}</span>
          <span className="ml-auto flex gap-0.5">
            {ORDERS.map((o) => (
              <button key={o.how} type="button" disabled={!selectedIds.length} title={t(`ie.order.${o.how}` as MessageKey)} aria-label={t(`ie.order.${o.how}` as MessageKey)}
                onClick={() => onOrder(o.how)} className="h-5 w-5 rounded border border-line text-[11px] text-muted enabled:hover:text-ink disabled:opacity-40">{o.icon}</button>
            ))}
          </span>
        </div>
        {layers.length > 8 ? (
          <div className="flex gap-1">
            <input value={query} placeholder={t("ie.findLayer")} aria-label={t("ie.findLayer")} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.stopPropagation()}
              className="h-6 min-w-0 flex-1 rounded border border-line bg-bg px-1.5 text-[11px]" />
            <select value={filter} aria-label={t("ie.filterLayer")} onChange={(e) => setFilter(e.target.value as Filter)} className="h-6 rounded border border-line bg-bg px-1 text-[11px]">
              {(Object.keys(GROUPS) as Filter[]).map((f) => <option key={f} value={f}>{t(`ie.filter.${f}` as MessageKey)}</option>)}
            </select>
          </div>
        ) : null}
      </div>
      <div ref={list} onScroll={(e) => setView({ top: e.currentTarget.scrollTop, height: e.currentTarget.clientHeight })} className="min-h-0 flex-1 overflow-y-auto text-[12px]">
        {layers.length === 0 ? <p className="px-3 py-1 text-[11px] text-muted">{t("ie.noLayers")}</p> : rows.length === 0 ? <p className="px-3 py-1 text-[11px] text-muted">{t("ie.noLayerFound")}</p> : null}
        <div className="relative" style={{ height: rows.length * ROW }}>
          {rows.slice(from, to).map(({ layer: l, title }, k) => (
            <div key={l.id} style={{ top: (from + k) * ROW, height: ROW }}
              className={`group absolute inset-x-1 flex items-center gap-1 rounded px-1 ${chosen.has(l.id) ? "bg-accent/20" : "hover:bg-panel-2"}`}>
              <button type="button" aria-label={t("ie.visible")} aria-pressed={l.visible} title={t("ie.visible")} className={`w-5 text-[12px] ${l.visible ? "" : "opacity-30"}`}
                onClick={() => onLayer({ ...l, visible: !l.visible })}>👁</button>
              <Thumb layer={l} calibration={calibration} />
              {l.group ? <span title={t("lk.grouped")} className="text-[10px] text-accent">▣</span> : null}
              {renaming === l.id ? (
                <input autoFocus aria-label={t("common.name")} className="min-w-0 flex-1 rounded border border-line bg-bg px-1 text-[12px]" defaultValue={l.name} maxLength={60}
                  onBlur={(e) => { if (e.target.value !== l.name) onLayer({ ...l, name: e.target.value }); setRenaming(null); }}
                  onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") setRenaming(null); }} />
              ) : (
                <button type="button" className={`min-w-0 flex-1 truncate py-0.5 text-left ${l.locked ? "text-muted" : ""}`} title={`${title} — ${t("ie.renameHint")}`}
                  onClick={(e) => { if (!l.locked) { clicked.current = l.id; onPick(l.id, e.shiftKey || e.ctrlKey || e.metaKey); } }} onDoubleClick={() => setRenaming(l.id)}>{title}</button>
              )}
              <button type="button" aria-label={t("ie.lockLayer")} aria-pressed={l.locked} title={t("ie.lockLayer")} className={`w-5 text-[11px] ${l.locked ? "" : "opacity-0 focus:opacity-60 group-hover:opacity-40"}`}
                onClick={() => onLayer({ ...l, locked: !l.locked })}>🔒</button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
