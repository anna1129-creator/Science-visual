"use client";

import { Badge, Button, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { CONTENT_KINDS, type ImageEditSpec } from "../types";
import { Section } from "./common";

export type ExportFormat = "png" | "tiff" | "svg" | "pdf" | "json";

/** 제출처 · 그림 종류(잠금을 정함) + 내보내기. */
export function ExportPanel({ venue, venues, content, locked, partialCount, size, dpi, busy, warnings, error, onVenue, onContent, onDpi, onExport }: {
  venue: string | null;
  venues: { id: string; name: string }[];
  content: ImageEditSpec["content"];
  locked: boolean;
  partialCount: number;
  size: { width: number; height: number };
  dpi: number;
  busy: ExportFormat | null;
  warnings: string[];
  error: string | null;
  onVenue: (venue: string | null) => void;
  onContent: (content: ImageEditSpec["content"]) => void;
  onDpi: (dpi: number) => void;
  onExport: (format: ExportFormat) => void;
}) {
  const { t } = useI18n();
  return (
    <>
      <Section title={t("ie.venue")} right={venue ? <Badge tone="warn">{t("ie.lockedBadge")}</Badge> : <Badge tone="ok">{t("ie.freeBadge")}</Badge>}>
        <Select value={venue ?? ""} onChange={(e) => onVenue(e.target.value || null)}>
          <option value="">{t("ie.noVenue")}</option>
          {venues.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
        </Select>
        <span className="text-[11px] text-muted">{t("ie.content")}</span>
        <Select value={content} onChange={(e) => onContent(e.target.value as ImageEditSpec["content"])}>
          {CONTENT_KINDS.map((c) => <option key={c} value={c}>{t(`ie.content.${c}` as MessageKey)}</option>)}
        </Select>
        <p className="text-[11px] text-muted">{venue ? t(`ie.rules.${content}` as MessageKey) : t("ie.venueFreeHelp")}</p>
        <p className="text-[11px] text-muted">{venue ? t("ie.aiLockedHelp") : t("ie.aiFreeHelp")}</p>
      </Section>
      <Section title={t("ie.export")}>
        <div className="flex flex-wrap gap-1">
          {(["png", "tiff", "svg", "pdf"] as const).map((f) => (
            <Button key={f} variant={f === "png" ? "primary" : "default"} disabled={busy !== null || (locked && partialCount > 0)} onClick={() => onExport(f)}>{busy === f ? t("common.loading") : f.toUpperCase()}</Button>
          ))}
          <Button disabled={busy !== null} onClick={() => onExport("json")}>{busy === "json" ? t("common.loading") : t("ie.record")}</Button>
        </div>
        <label className="flex items-center gap-1 text-[11px]"><span className="text-muted">DPI</span>
          <div className="w-20"><TextInput type="number" min={72} max={1200} defaultValue={dpi} key={dpi}
            onBlur={(e) => { const v = Math.round(Number(e.target.value)); if (v >= 72 && v <= 1200 && v !== dpi) onDpi(v); }} /></div>
          <span className="num text-muted">{t("ie.printSize", { w: ((size.width / dpi) * 25.4).toFixed(1), h: ((size.height / dpi) * 25.4).toFixed(1) })}</span>
        </label>
        <p className="text-[11px] text-muted">{t("ie.exportNote")}</p>
        {warnings.map((w) => <Notice key={w} tone="warning">{t(`ie.warn.${w}` as MessageKey)}</Notice>)}
        {error ? <Notice tone="error">{error}</Notice> : null}
      </Section>
    </>
  );
}
