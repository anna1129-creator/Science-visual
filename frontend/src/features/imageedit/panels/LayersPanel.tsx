"use client";

import { useState } from "react";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Layer } from "../types";

/** 레이어 칸(늘 오른쪽 아래 같은 자리): 보이기 · 잠금 · 이름(두 번 눌러 바꾸기) · 순서. 위가 앞. */
export function LayersPanel({ layers, selectedIds, onPick, onLayer, onReorder }: {
  layers: Layer[];
  selectedIds: string[];
  onPick: (id: string, additive: boolean) => void;
  onLayer: (layer: Layer) => void;
  onReorder: (from: number, to: number) => void;
}) {
  const { t } = useI18n();
  const [renaming, setRenaming] = useState<string | null>(null);
  const name = (l: Layer, i: number) => l.name || (l.kind === "text" ? l.text.split("\n")[0].slice(0, 24) : `${t(`ie.kind.${l.kind}` as MessageKey)} ${i + 1}`);
  return (
    <div className="flex min-h-0 flex-col">
      <div className="border-b border-line px-3 py-1.5" title={t("ie.layersHelp")}>
        <div className="text-[12px] font-semibold">{t("ie.layers")}</div>
        <div className="truncate text-[10px] text-muted">{t("ie.layersHelp")}</div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-1 py-1 text-[12px]">
        {layers.length === 0 ? <p className="px-2 text-[11px] text-muted">{t("ie.noLayers")}</p> : null}
        {[...layers].reverse().map((l) => {
          const i = layers.indexOf(l);
          return (
            <div key={l.id} className={`group flex items-center gap-1 rounded px-1 py-0.5 ${selectedIds.includes(l.id) ? "bg-accent/20" : "hover:bg-panel-2"}`}>
              <button type="button" aria-label={t("ie.visible")} title={t("ie.visible")} className={`w-5 text-[12px] ${l.visible ? "" : "opacity-30"}`}
                onClick={() => onLayer({ ...l, visible: !l.visible })}>👁</button>
              <button type="button" aria-label={t("ie.lockLayer")} title={t("ie.lockLayer")} className={`w-4 text-[11px] ${l.locked ? "" : "opacity-0 group-hover:opacity-40"}`}
                onClick={() => onLayer({ ...l, locked: !l.locked })}>🔒</button>
              {l.group ? <span title={t("lk.grouped")} className="text-[10px] text-accent">▣</span> : null}
              {renaming === l.id ? (
                <input autoFocus aria-label={t("common.name")} className="min-w-0 flex-1 rounded border border-line bg-bg px-1 text-[12px]" defaultValue={l.name} maxLength={60}
                  onBlur={(e) => { if (e.target.value !== l.name) onLayer({ ...l, name: e.target.value }); setRenaming(null); }}
                  onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") setRenaming(null); }} />
              ) : (
                <button type="button" className={`min-w-0 flex-1 truncate py-0.5 text-left ${l.locked ? "text-muted" : ""}`} title={t("ie.renameHint")}
                  onClick={(e) => !l.locked && onPick(l.id, e.shiftKey)} onDoubleClick={() => setRenaming(l.id)}>{name(l, i)}</button>
              )}
              <span className="flex opacity-0 group-hover:opacity-100">
                <button type="button" aria-label={t("ie.up")} disabled={i === layers.length - 1} className="px-0.5 text-muted disabled:opacity-30" onClick={() => onReorder(i, i + 1)}>▲</button>
                <button type="button" aria-label={t("ie.down")} disabled={i === 0} className="px-0.5 text-muted disabled:opacity-30" onClick={() => onReorder(i, i - 1)}>▼</button>
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
