"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { LinkStatus } from "../links";
import type { Layer, Link } from "../types";

/** 연결 · 묶음 칸: 묶기 · 풀기, 두 요소 연결, 자동으로 찾기, 연결마다 따라가기/그대로 · 상태 · 다시 붙이기 · 끊기. */
export function LinksPanel({ layers, links, statuses, selectedIds, onGroup, onUngroup, onConnect, onAuto, onMode, onReattach, onRemove, onPick }: {
  layers: Layer[];
  links: Link[];
  statuses: Record<string, LinkStatus>;
  selectedIds: string[];
  onGroup: () => void;
  onUngroup: () => void;
  onConnect: () => void;
  onAuto: () => void;
  onMode: (id: string, mode: Link["mode"]) => void;
  onReattach: (id: string) => void;
  onRemove: (id: string) => void;
  onPick: (ids: string[]) => void;
}) {
  const { t } = useI18n();
  const byId = new Map(layers.map((l) => [l.id, l]));
  const name = (id: string) => {
    const l = byId.get(id);
    if (!l) return t("lk.missing");
    return l.name || (l.kind === "text" ? l.text.split("\n")[0].slice(0, 18) : `${t(`ie.kind.${l.kind}` as MessageKey)} ${layers.indexOf(l) + 1}`);
  };
  const selected = layers.filter((l) => selectedIds.includes(l.id));
  const grouped = selected.some((l) => l.group);
  // 고른 요소와 관계된 연결을 위로, 끊어진 것을 그다음으로
  const rank = (k: Link) => (selectedIds.includes(k.from) || selectedIds.includes(k.to) ? 0 : 2) + (statuses[k.id] === "ok" ? 1 : 0);
  const sorted = [...links].sort((a, b) => rank(a) - rank(b));
  const btn = "h-7 rounded border border-line px-2 text-[12px] text-muted hover:text-ink disabled:opacity-40";
  return (
    <div className="flex flex-col gap-2 p-3 text-[12px]">
      <div>
        <div className="font-semibold">{t("lk.title")}</div>
        <p className="text-[11px] text-muted">{t("lk.help")}</p>
      </div>
      <div className="flex flex-wrap gap-1">
        <button type="button" className={btn} disabled={selected.length < 2} title={t("lk.groupHelp")} onClick={onGroup}>{t("lk.group")}</button>
        <button type="button" className={btn} disabled={!grouped} title={t("lk.groupHelp")} onClick={onUngroup}>{t("lk.ungroup")}</button>
        <button type="button" className={btn} disabled={selected.length !== 2} title={t("lk.connectHelp")} onClick={onConnect}>{t("lk.connect")}</button>
        <button type="button" className={btn} onClick={onAuto}>{t("lk.auto")}</button>
      </div>
      {links.length === 0 ? <p className="text-[11px] text-muted">{t("lk.none")}</p> : (
        <ul className="flex flex-col gap-1">
          {sorted.map((k) => {
            const status = statuses[k.id] ?? "ok";
            const bad = status !== "ok";
            return (
              <li key={k.id} className={`rounded border px-2 py-1 ${bad ? "border-err/70 bg-err/10" : "border-line"}`}>
                <button type="button" className="block w-full truncate text-left" onClick={() => onPick([k.from, k.to].filter((id) => byId.has(id)))}>
                  <span className={bad ? "text-err" : "text-ok"}>{bad ? "⚠" : "●"}</span> {name(k.from)}
                  <span className="text-muted"> ({t(`lk.end.${k.end}` as MessageKey)}) → </span>{name(k.to)}
                </button>
                <div className="mt-1 flex flex-wrap items-center gap-1">
                  <select aria-label={t("lk.modeLabel")} value={k.mode} onChange={(e) => onMode(k.id, e.target.value as Link["mode"])}
                    className="h-6 rounded border border-line bg-bg px-1 text-[11px]" title={t("lk.modeHelp")}>
                    <option value="follow">{t("lk.follow")}</option>
                    <option value="stay">{t("lk.stay")}</option>
                  </select>
                  <span className={`whitespace-nowrap text-[11px] ${bad ? "text-err" : "text-muted"}`}>{t(`lk.${status}` as MessageKey)}</span>
                  <span className="ml-auto flex gap-1">
                    {status === "broken" ? <button type="button" className="h-6 whitespace-nowrap rounded border border-accent/60 px-1.5 text-[11px]" onClick={() => onReattach(k.id)}>{t("lk.reattach")}</button> : null}
                    <button type="button" className="h-6 whitespace-nowrap rounded border border-line px-1.5 text-[11px] text-muted hover:text-err" onClick={() => onRemove(k.id)}>{t("lk.remove")}</button>
                  </span>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
