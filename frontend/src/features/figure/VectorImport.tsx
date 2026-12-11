"use client";

import { useRef, useState, type PointerEvent } from "react";
import { Button, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { vectorSources, type VectorRegion, type VectorSource } from "@/lib/api/endpoints";

/**
 * PDF 쪽 고르기 + 그림 부분을 끌어서 네모로 고르기 → 모양으로 가져오기.
 * 영역은 쪽 왼쪽 위 기준 비율(0~1)로 서버에 보낸다.
 */
export function VectorImport({ projectId, source, name, onDone, onCancel }: {
  projectId: number;
  source: VectorSource;
  name: string;
  onDone: (docId: number) => void;
  onCancel: () => void;
}) {
  const { t, tError } = useI18n();
  const [page, setPage] = useState(0);
  const [region, setRegion] = useState<VectorRegion | null>(null);
  const [drag, setDrag] = useState<{ x: number; y: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const box = useRef<HTMLDivElement>(null);
  const size = source.pages[page] ?? { width: 1, height: 1 };

  const at = (e: PointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  const down = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = at(e);
    setDrag(p);
    setRegion({ x: p.x, y: p.y, w: 0, h: 0 });
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag) return;
    const p = at(e);
    setRegion({ x: Math.min(drag.x, p.x), y: Math.min(drag.y, p.y), w: Math.abs(p.x - drag.x), h: Math.abs(p.y - drag.y) });
  };
  const up = () => {
    setDrag(null);
    if (region && (region.w < 0.01 || region.h < 0.01)) setRegion(null);
  };

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await vectorSources.importShapes(projectId, source.sha256, name, page, region);
      onDone(out.doc.id);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={t("vi.title")}>
      <div className="flex max-h-full w-full max-w-3xl flex-col gap-2 rounded border border-line bg-panel p-3 text-[12px] shadow-2xl">
        <div className="flex items-center gap-2">
          <h2 className="text-[14px] font-semibold">{t("vi.title")}</h2>
          <span className="truncate text-muted">{source.filename}</span>
          {source.pages.length > 1 ? (
            <label className="ml-auto flex items-center gap-1">
              <span className="text-muted">{t("vi.page")}</span>
              <span className="w-24">
                <Select value={page} onChange={(e) => { setPage(Number(e.target.value)); setRegion(null); }}>
                  {source.pages.map((_, i) => <option key={i} value={i}>{i + 1} / {source.pages.length}</option>)}
                </Select>
              </span>
            </label>
          ) : null}
        </div>
        <p className="text-muted">{t("vi.help")}</p>
        <div className="min-h-0 flex-1 overflow-auto rounded border border-line bg-[#1b1e23] p-2">
          <div ref={box} className="relative mx-auto touch-none select-none" style={{ aspectRatio: `${size.width} / ${size.height}`, maxHeight: "65vh", cursor: "crosshair" }}
            onPointerDown={down} onPointerMove={move} onPointerUp={up}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={vectorSources.pageUrl(projectId, source.sha256, page)} alt="" draggable={false} className="h-full w-full bg-white object-contain" />
            {region ? (
              <div className="pointer-events-none absolute border-2 border-accent bg-accent/10"
                style={{ left: `${region.x * 100}%`, top: `${region.y * 100}%`, width: `${region.w * 100}%`, height: `${region.h * 100}%` }} />
            ) : null}
          </div>
        </div>
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        <div className="flex items-center gap-2">
          <span className="text-muted">{region ? t("vi.picked") : t("vi.whole")}</span>
          {region ? <Button variant="ghost" onClick={() => setRegion(null)}>{t("vi.clear")}</Button> : null}
          <span className="ml-auto" />
          <Button variant="ghost" disabled={busy} onClick={onCancel}>{t("common.cancel")}</Button>
          <Button variant="primary" disabled={busy} onClick={() => void run()}>{busy ? t("vi.importing") : t("vi.import")}</Button>
        </div>
      </div>
    </div>
  );
}
