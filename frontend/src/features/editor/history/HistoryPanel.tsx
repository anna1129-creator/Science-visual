"use client";

import { useState } from "react";
import { Badge, Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { diffScenes, type HistoryEntry, type HistoryLabel } from "../state/history";
import { useEditor } from "../state/store";
import { ChangeList } from "./ChangeList";

const TONE = { computation: "warn", structure: "info", visual: "accent", view: "muted", camera: "muted" } as const;

/** 편집 기록: 실행 취소 · 다시 실행 · 그 시점으로 · 미리 보기 · 지금과 비교. */
export function HistoryPanel() {
  const { t, locale } = useI18n();
  const past = useEditor((s) => s.past);
  const future = useEditor((s) => s.future);
  const scene = useEditor((s) => s.scene);
  const undo = useEditor((s) => s.undo);
  const redo = useEditor((s) => s.redo);
  const goBack = useEditor((s) => s.goBack);
  const setPreview = useEditor((s) => s.setPreview);
  const [comparing, setComparing] = useState<number | null>(null);
  const label = (l: HistoryLabel) => t(l.key as MessageKey, l.params);
  const entries = [...past].reverse();

  const row = (entry: HistoryEntry, index: number) => {
    const steps = index + 1;
    return (
      <li key={`${entry.at}-${index}`} className="flex flex-col gap-1 py-1.5">
        <div className="flex items-center gap-1">
          <Badge tone={TONE[entry.category]}>{t(`history.category.${entry.category}` as MessageKey)}</Badge>
          <span className="min-w-0 flex-1 truncate">{label(entry.label)}</span>
          <span className="num text-[10px] text-muted">{new Date(entry.at).toLocaleTimeString(locale)}</span>
        </div>
        <div className="flex gap-1">
          <Button onClick={() => goBack(steps)}>{t("history.goBack")}</Button>
          <Button onClick={() => setPreview({ scene: entry.scene, label: label(entry.label) })}>{t("history.preview")}</Button>
          <Button active={comparing === index} onClick={() => setComparing(comparing === index ? null : index)}>
            {t("history.compare")}
          </Button>
        </div>
        {comparing === index ? <ChangeList changes={diffScenes(entry.scene, scene)} /> : null}
      </li>
    );
  };

  return (
    <div className="flex flex-col gap-2 p-2 text-[12px]">
      <div className="flex flex-wrap items-center gap-1">
        <Button disabled={!past.length} onClick={undo} title="Ctrl+Z">
          ↶ {t("history.undo")} ({past.length})
        </Button>
        <Button disabled={!future.length} onClick={redo} title="Ctrl+Shift+Z / Ctrl+Y">
          ↷ {t("history.redo")} ({future.length})
        </Button>
      </div>
      <p className="text-[11px] text-muted">{t("history.note")}</p>
      {entries.length === 0 ? <p className="text-[11px] text-muted">{t("history.empty")}</p> : null}
      <ul className="divide-y divide-line">{entries.map((entry, i) => row(entry, i))}</ul>
    </div>
  );
}
