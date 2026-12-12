"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { vectorSources } from "@/lib/api/endpoints";
import type { ImageEditSpec, Layer, Origin } from "./types";

/** 가져오면서 모양 그대로 옮기지 못한 것(있는 것만). 빠진 것이 있으면 tone 이 warn. */
export function importReport(origin: Origin, layers: Layer[]): { key: string; count: number; warn: boolean }[] {
  const role = (r: string) => layers.filter((l) => l.kind === "image" && l.role === r).length;
  return [
    { key: "vi.report.truncated", count: origin.truncated, warn: true },
    { key: "vi.report.skipped", count: origin.skipped, warn: true },
    { key: "vi.report.points", count: origin.points, warn: false },
    { key: "vi.report.photos", count: role("photo") + role("shade") + role("shape"), warn: false },
    { key: "vi.report.traced", count: origin.traced, warn: false },
  ].filter((r) => r.count > 0);
}

/** 가져온 뒤 한 번 보여 주는 안내: 무엇이 그림으로 들어왔고 무엇이 빠졌는지. */
export function ImportNotice({ spec, onCompare, onClose }: { spec: ImageEditSpec; onCompare: () => void; onClose: () => void }) {
  const { t } = useI18n();
  if (!spec.origin || spec.origin.checked) return null;
  const rows = importReport(spec.origin, spec.layers);
  const missing = rows.some((r) => r.warn);
  return (
    <div role="status" className={`flex shrink-0 items-start gap-3 border-b bg-panel px-3 py-2 text-[12px] ${missing ? "border-err/70" : "border-accent/60"}`}>
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{missing ? t("vi.report.titleMissing") : t("vi.report.title", { count: spec.layers.length })}</div>
        {rows.length ? (
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px]">
            {rows.map((r) => <li key={r.key} className={r.warn ? "text-err" : "text-muted"}>{t(r.key as "vi.report.points", { count: r.count })}</li>)}
          </ul>
        ) : null}
        <p className="mt-1 text-[11px] text-muted">{t("vi.report.fonts")}</p>
      </div>
      <div className="flex shrink-0 gap-1.5">
        <Button onClick={onCompare}>{t("vi.compare")}</Button>
        <Button variant="primary" onClick={onClose}>{t("vi.report.ok")}</Button>
      </div>
    </div>
  );
}

/** 원본과 비교: 캔버스 위 왼쪽에 원본을 겹치고, 막대를 끌어 경계를 옮긴다. */
export function OriginalOverlay({ projectId, origin, at }: { projectId: number; origin: Origin; at: number }) {
  const { t } = useI18n();
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={vectorSources.regionUrl(projectId, origin.sha256, origin.page, origin.region, 2400)} alt={t("vi.original")} draggable={false}
        className="absolute inset-0 h-full w-full bg-white" style={{ clipPath: `inset(0 ${100 - at}% 0 0)` }} />
      <div className="absolute inset-y-0 w-0.5 bg-accent" style={{ left: `${at}%` }} />
    </div>
  );
}

/** 비교할 때 캔버스 아래에 뜨는 막대. */
export function CompareBar({ at, onAt, onClose }: { at: number; onAt: (v: number) => void; onClose: () => void }) {
  const { t } = useI18n();
  const [before, setBefore] = useState<number | null>(null);
  return (
    <div className="absolute inset-x-0 bottom-28 z-10 mx-auto flex w-fit items-center gap-2 rounded border border-accent/60 bg-panel px-3 py-1.5 text-[12px] shadow-lg">
      <button type="button" className="rounded border border-line px-1.5 hover:border-accent" title={t("vi.holdOriginal")}
        onPointerDown={() => { setBefore(at); onAt(100); }} onPointerUp={() => { if (before !== null) onAt(before); setBefore(null); }} onPointerLeave={() => { if (before !== null) onAt(before); setBefore(null); }}>{t("vi.original")}</button>
      <input type="range" min={0} max={100} value={at} aria-label={t("vi.compare")} className="w-64" onChange={(e) => onAt(Number(e.target.value))} />
      <span>{t("vi.now")}</span>
      <button type="button" className="text-muted hover:text-ink" aria-label={t("common.close")} onClick={onClose}>✕</button>
    </div>
  );
}
