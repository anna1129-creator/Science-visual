"use client";

import { useEffect, useRef, useState, type PointerEvent } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { vectorSources, type FoundFigure, type VectorRegion, type VectorSource } from "@/lib/api/endpoints";

type Edge = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";
const EDGES: { edge: Edge; x: number; y: number; cursor: string }[] = [
  { edge: "nw", x: 0, y: 0, cursor: "nwse-resize" }, { edge: "n", x: 50, y: 0, cursor: "ns-resize" }, { edge: "ne", x: 100, y: 0, cursor: "nesw-resize" },
  { edge: "e", x: 100, y: 50, cursor: "ew-resize" }, { edge: "se", x: 100, y: 100, cursor: "nwse-resize" }, { edge: "s", x: 50, y: 100, cursor: "ns-resize" },
  { edge: "sw", x: 0, y: 100, cursor: "nesw-resize" }, { edge: "w", x: 0, y: 50, cursor: "ew-resize" },
];
type Drag = { mode: "new"; x: number; y: number } | { mode: "edge"; edge: Edge; from: VectorRegion };

/** 네모의 한 변이나 귀퉁이를 p 로 끌었을 때(뒤집혀도 폭 · 높이가 0 이상). */
export function dragEdge(r: VectorRegion, edge: Edge, p: { x: number; y: number }): VectorRegion {
  const x0 = edge.includes("w") ? p.x : r.x, x1 = edge.includes("e") ? p.x : r.x + r.w;
  const y0 = edge.includes("n") ? p.y : r.y, y1 = edge.includes("s") ? p.y : r.y + r.h;
  return { x: Math.min(x0, x1), y: Math.min(y0, y1), w: Math.abs(x1 - x0), h: Math.abs(y1 - y0) };
}

/**
 * 논문 PDF 에서 그림 고르기: 왼쪽에 찾은 그림과 쪽 목록, 오른쪽에 큰 쪽. 찾은 그림을 누르면 네모까지 잡히고,
 * 네모는 손잡이로 고치거나 새로 끌어 그린다. 영역은 쪽 왼쪽 위 기준 비율(0~1)로 서버에 보낸다.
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
  const [found, setFound] = useState<FoundFigure[] | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const box = useRef<HTMLDivElement>(null);
  const size = source.pages[page] ?? { width: 1, height: 1 };
  const same = (f: FoundFigure) => f.page === page && region !== null && f.x === region.x && f.y === region.y && f.w === region.w && f.h === region.h;
  const current = found?.find(same) ?? null;

  const pick = (f: FoundFigure) => {
    setPage(f.page);
    setRegion({ x: f.x, y: f.y, w: f.w, h: f.h });
  };
  useEffect(() => {
    let live = true;
    void vectorSources.figures(projectId, source.sha256).then((list) => {
      if (!live) return;
      setFound(list);
      if (list[0]) pick(list[0]);
    }, () => live && setFound([])); // 못 찾아도 쪽에서 직접 고를 수 있다
    return () => { live = false; };
  }, [projectId, source.sha256]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !busy) onCancel(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onCancel]);

  const at = (e: PointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const edge = (e.target as HTMLElement).dataset.edge as Edge | undefined;
    if (edge && region) return setDrag({ mode: "edge", edge, from: region });
    setDrag({ mode: "new", ...at(e) });
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag) return;
    const p = at(e);
    if (drag.mode === "edge") return setRegion(dragEdge(drag.from, drag.edge, p));
    const next = { x: Math.min(drag.x, p.x), y: Math.min(drag.y, p.y), w: Math.abs(p.x - drag.x), h: Math.abs(p.y - drag.y) };
    if (next.w > 0.01 || next.h > 0.01) setRegion(next);
  };
  const up = () => {
    setDrag(null);
    if (region && (region.w < 0.01 || region.h < 0.01)) setRegion(null);
  };

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const label = current?.label ? `${name.slice(0, 100)} ${current.label}` : name;
      const out = await vectorSources.importShapes(projectId, source.sha256, label, page, region);
      onDone(out.doc.id);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };

  const heading = "px-1 text-[11px] font-semibold text-muted";
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-3" role="dialog" aria-modal="true" aria-label={t("vi.title")}>
      <div className="flex h-full w-full max-w-6xl flex-col gap-2 rounded border border-line bg-panel p-3 text-[12px] shadow-2xl">
        <div className="flex items-baseline gap-2">
          <h2 className="text-[14px] font-semibold">{t("vi.title")}</h2>
          <span className="truncate text-muted">{source.filename}</span>
        </div>
        <p className="text-muted">{t("vi.help")}</p>
        <div className="flex min-h-0 flex-1 gap-2">
          <nav className="flex w-52 shrink-0 flex-col gap-1.5 overflow-y-auto rounded border border-line p-1.5">
            <span className={heading}>{found === null ? t("vi.finding") : t("vi.found", { count: found.length })}</span>
            {found?.length === 0 ? <p className="px-1 text-[11px] text-muted">{t("vi.foundNone")}</p> : null}
            {found?.map((f, i) => (
              <button key={i} type="button" aria-pressed={f === current} onClick={() => pick(f)} onDoubleClick={() => void run()}
                className={`shrink-0 overflow-hidden rounded border text-left ${f === current ? "border-accent ring-1 ring-accent" : "border-line hover:border-accent"}`}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img loading="lazy" src={vectorSources.regionUrl(projectId, source.sha256, f.page, [f.x, f.y, f.w, f.h], 400)} alt="" className="max-h-32 w-full bg-white object-contain" />
                <span className="flex justify-between px-1.5 py-0.5"><b>{f.label || t("vi.unnamed")}</b><span className="text-muted">{t("vi.pageN", { page: f.page + 1 })}</span></span>
              </button>
            ))}
            <span className={heading}>{t("vi.allPages", { count: source.pages.length })}</span>
            <div className="grid grid-cols-2 gap-1.5">
              {source.pages.map((p, i) => (
                <button key={i} type="button" aria-pressed={i === page} onClick={() => { setPage(i); setRegion(null); }}
                  className={`overflow-hidden rounded border ${i === page ? "border-accent ring-1 ring-accent" : "border-line hover:border-accent"}`}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img loading="lazy" src={vectorSources.pageUrl(projectId, source.sha256, i, 260)} alt="" className="w-full bg-white" style={{ aspectRatio: `${p.width} / ${p.height}` }} />
                  <span className="num text-[11px]">{i + 1}</span>
                </button>
              ))}
            </div>
          </nav>
          <div className="min-h-0 min-w-0 flex-1 overflow-auto rounded border border-line bg-[#1b1e23] p-2">
            <div ref={box} className="relative mx-auto w-full max-w-[820px] touch-none select-none" style={{ aspectRatio: `${size.width} / ${size.height}`, cursor: "crosshair" }}
              onPointerDown={down} onPointerMove={move} onPointerUp={up}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={vectorSources.pageUrl(projectId, source.sha256, page, 1800)} alt="" draggable={false} className="h-full w-full bg-white" />
              {region ? (
                <div className="pointer-events-none absolute border-2 border-accent shadow-[0_0_0_9999px_rgba(0,0,0,0.35)]" style={{ left: `${region.x * 100}%`, top: `${region.y * 100}%`, width: `${region.w * 100}%`, height: `${region.h * 100}%` }}>
                  {EDGES.map((k) => (
                    <span key={k.edge} data-edge={k.edge} className="pointer-events-auto absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-sm border border-accent bg-white"
                      style={{ left: `${k.x}%`, top: `${k.y}%`, cursor: k.cursor }} />
                  ))}
                </div>
              ) : null}
            </div>
          </div>
        </div>
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        <div className="flex items-center gap-2">
          <span>{current?.label ? t("vi.pickedFigure", { name: current.label, page: page + 1 }) : region ? t("vi.pickedArea", { page: page + 1 }) : t("vi.pickedPage", { page: page + 1 })}</span>
          {region ? <Button variant="ghost" onClick={() => setRegion(null)}>{t("vi.clear")}</Button> : null}
          <span className="ml-auto" />
          <Button variant="ghost" disabled={busy} onClick={onCancel}>{t("common.cancel")}</Button>
          <Button variant="primary" disabled={busy} onClick={() => void run()}>{busy ? t("vi.importing") : t("vi.import")}</Button>
        </div>
      </div>
    </div>
  );
}
