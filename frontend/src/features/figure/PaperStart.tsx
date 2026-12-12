"use client";

import { useEffect, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { vectorSources, type FoundFigure, type VectorSource } from "@/lib/api/endpoints";
import type { LibraryPaper } from "@/lib/api/types";
import { drawable, PaperCard } from "./PaperFigures";
import { ReadPaper, readsParts } from "./ReadPaper";

/**
 * 논문 PDF 를 넣은 직후: 나온 그림부터 보여 준다.
 * 왼쪽 = 논문 내용으로 새로 그린 그림(읽어 둔 논문이면 바로, 아니면 요금을 보고 읽기), 오른쪽 = 논문에 실린 그림(무료, 누르면 고치기).
 */
export function PaperStart({ projectId, source, file, paper, busy, onDraw, onRead, onOpen, onManual, onClose }: {
  projectId: number;
  source: VectorSource;
  file: File;
  /** 읽어 둔 논문이면 보관함의 것. */
  paper: LibraryPaper | undefined;
  busy: boolean;
  onDraw: (sha256: string, read: { id: string; project_id: number }, pages?: boolean) => void;
  onRead: (sha256: string, read: { id: string; project_id: number }) => void;
  onOpen: (docId: number) => void;
  onManual: () => void;
  onClose: () => void;
}) {
  const { t, tError } = useI18n();
  const [found, setFound] = useState<FoundFigure[] | null>(null);
  const [opening, setOpening] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    let live = true;
    void vectorSources.figures(projectId, source.sha256).then((list) => live && setFound(list), () => live && setFound([]));
    return () => { live = false; };
  }, [projectId, source.sha256]);

  const name = file.name.replace(/\.[^.]+$/, "") || "Figure";
  const take = async (f: FoundFigure, i: number) => {
    setOpening(i);
    setError(null);
    try {
      const out = await vectorSources.importShapes(projectId, source.sha256, f.label ? `${name.slice(0, 100)} ${f.label}` : name, f.page, { x: f.x, y: f.y, w: f.w, h: f.h });
      onOpen(out.doc.id);
    } catch (e) {
      setError(e);
      setOpening(null);
    }
  };
  const read = paper && drawable(paper);
  return (
    <div className="flex flex-col gap-3 rounded border border-accent bg-bg p-3">
      <div className="flex items-baseline gap-2">
        <h3 className="min-w-0 truncate text-[14px] font-semibold">{t("ps.title", { file: file.name })}</h3>
        <span className="ml-auto" />
        <Button variant="ghost" onClick={onClose}>{t("ps.other")}</Button>
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      <div className="grid items-start gap-3 md:grid-cols-2">
        <section className="flex flex-col gap-2">
          <h4 className="text-[13px] font-semibold">{t("ps.newTitle")}</h4>
          {paper && read ? <PaperCard paper={paper} read={read} busy={busy} onOpen={() => onDraw(paper.sha256, read)} onPages={() => onDraw(paper.sha256, read, true)} /> : <p className="text-[12px] text-muted">{t("ps.newHelp")}</p>}
          {read && readsParts(read) ? null : <ReadPaper file={file} again={Boolean(read)} projectFor={async () => projectId} onRead={onRead} />}
        </section>
        <section className="flex flex-col gap-2">
          <h4 className="text-[13px] font-semibold">{found === null ? t("vi.finding") : t("ps.foundTitle", { count: found.length })}</h4>
          <p className="text-[12px] text-muted">{found?.length === 0 ? t("ps.foundNone") : t("ps.foundHelp")}</p>
          <ul className="grid max-h-[28rem] grid-cols-2 gap-2 overflow-y-auto">
            {found?.map((f, i) => (
              <li key={i}>
                <button type="button" disabled={opening !== null} onClick={() => void take(f, i)}
                  className="flex w-full flex-col overflow-hidden rounded border border-line text-left hover:border-accent disabled:opacity-60">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img loading="lazy" src={vectorSources.regionUrl(projectId, source.sha256, f.page, [f.x, f.y, f.w, f.h], 500)} alt="" className="h-32 w-full bg-white object-contain" />
                  <span className="flex justify-between px-1.5 py-1 text-[11px]"><b>{opening === i ? t("vi.importing") : f.label || t("vi.unnamed")}</b><span className="text-muted">{t("vi.pageN", { page: f.page + 1 })}</span></span>
                </button>
              </li>
            ))}
          </ul>
          <div><Button disabled={opening !== null} onClick={onManual}>{t("ps.manual")}</Button></div>
        </section>
      </div>
    </div>
  );
}
