"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { makePages } from "@/features/imageedit/pages";
import { loadFonts } from "@/features/imageedit/textSize";
import type { ImageDoc } from "@/features/imageedit/types";
import { paperFigures, papers } from "@/lib/api/endpoints";
import type { LibraryPaper, ProjectSummary } from "@/lib/api/types";
import { LeftOut } from "./LeftOut";
import { readsParts } from "./ReadPaper";

/** 논문마다 그림으로 그릴 읽기(가장 최근 것). 질문 답변 같은 다른 종류는 뺀다. */
export const drawable = (paper: LibraryPaper) => paper.reads.find((r) => r.kind === "structure");

/** 이 논문으로 이미 만든 그림 가운데 가장 최근 것. */
export const madeFrom = (images: ImageDoc[], sha256: string) =>
  images.filter((d) => d.spec.paper?.sha256 === sha256).sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];

/** 논문 하나: 읽은 내용으로 그린 그림(누르면 열림) · 제목 · 그림에서 뺀 것. */
export function PaperCard({ paper, read, busy, drawing, made, onOpen, onAgain, onPages, onSource }: {
  paper: LibraryPaper; read: LibraryPaper["reads"][number]; busy: boolean; drawing?: boolean; made?: boolean; onOpen: () => void; onAgain?: () => void; onPages?: () => void; onSource?: () => void;
}) {
  const { t } = useI18n();
  return (
    <div className="flex h-full flex-col gap-2 rounded border border-line p-2">
      <button type="button" disabled={busy} aria-label={t("pf.open", { title: paper.title })} className="block h-56 overflow-hidden rounded border border-line bg-panel-2 hover:border-accent" onClick={onOpen}>
        <Preview key={read.id} src={paperFigures.previewUrl(paper.sha256, read.id)} />
      </button>
      <div className="font-medium leading-snug" title={paper.file}>{paper.title}</div>
      {readsParts(read) ? null : <p className="text-[11px] text-muted">{t("pf.oldNote")}</p>}
      <LeftOut notes={read.structure_notes} />
      <div className="mt-auto flex flex-wrap gap-2">
        <Button variant="primary" disabled={busy} onClick={onOpen}>{drawing ? t("pf.drawing") : made ? t("pf.continue") : t("pf.edit")}</Button>
        {onPages ? <Button disabled={busy} title={t("set.makeHelp")} onClick={onPages}>{t("set.fromPaper")}</Button> : null}
        {onSource ? <Button disabled={busy} title={t(paper.has_source ? "pf.sourceHelp" : "pf.sourceMissing")} onClick={onSource}>{t(readsParts(read) ? "pf.source" : "pf.sourceOld")}</Button> : null}
        {made && onAgain ? <Button disabled={busy} onClick={onAgain}>{t("pf.again")}</Button> : null}
      </div>
    </div>
  );
}

/** 읽은 논문들의 그림(돈이 들지 않음). first = 먼저 보일 논문을 읽은 프로젝트. */
export function PaperFigures({ images, projects, projectFor, first, list: given, onSource, onError }: {
  images: ImageDoc[]; projects: ProjectSummary[]; projectFor: () => Promise<number>; first?: number; list?: LibraryPaper[] | null; onSource?: (paper: LibraryPaper) => void; onError: (e: unknown) => void;
}) {
  const { t } = useI18n();
  const [own, setOwn] = useState<LibraryPaper[] | null>(null);
  const list = given === undefined ? own : given;
  const { busy, draw, open } = useDrawPaper(projects, projectFor, onError);
  useEffect(() => {
    if (given === undefined) papers.library().then(setOwn, (e) => { setOwn([]); onError(e); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const mine = (p: LibraryPaper) => Number(p.reads.some((r) => r.project_id === first));
  const shown = (list ?? []).filter(drawable).sort((a, b) => mine(b) - mine(a));
  if (list === null) return <p className="text-[12px] text-muted">{t("common.loading")}</p>;
  if (!shown.length) return <p className="text-[12px] text-muted">{t("pf.none")}</p>;
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {shown.map((paper) => {
        const read = drawable(paper)!, made = madeFrom(images, paper.sha256);
        return (
          <li key={paper.sha256}>
            <PaperCard paper={paper} read={read} busy={busy !== ""} drawing={busy === paper.sha256} made={Boolean(made)}
              onOpen={() => (made ? open(made.id) : void draw(paper.sha256, read))} onAgain={() => void draw(paper.sha256, read)} onPages={() => void draw(paper.sha256, read, true)} onSource={onSource && (() => onSource(paper))} />
          </li>
        );
      })}
    </ul>
  );
}

/** 읽은 논문을 그림 문서로 만들어 연다. 논문을 읽은 프로젝트가 남아 있으면 거기에, 없으면 고른 프로젝트에. */
export function useDrawPaper(projects: ProjectSummary[], projectFor: () => Promise<number>, onError: (e: unknown) => void) {
  const router = useRouter();
  const [busy, setBusy] = useState("");
  const open = (id: number) => router.push(`/figure/image/${id}`);
  const draw = async (sha256: string, read: { id: string; project_id: number }, pages = false) => {
    setBusy(sha256);
    onError(null);
    try {
      const project = projects.some((p) => p.id === read.project_id) ? read.project_id : await projectFor();
      const doc = await paperFigures.create(sha256, read.id, project);
      if (!pages) return open(doc.id);
      await loadFonts(); // 글자 상자를 재서 종이 크기를 정한다
      const made = await makePages(doc, doc.spec, { width: 0, height: 0 }, true, null);
      open((made[0] ?? doc).id);
    } catch (e) {
      onError(e);
      setBusy("");
    }
  };
  return { busy, draw, open };
}

/** 미리 보기. 처음 한 번은 서버가 그리는 데 몇 초 걸린다. */
function Preview({ src }: { src: string }) {
  const { t } = useI18n();
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  return (
    <span className="relative block h-full">
      {state === "ready" ? null : (
        <span role="status" className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-4 text-center text-[12px] text-muted">
          {state === "loading" ? <span aria-hidden className="h-6 w-6 animate-spin rounded-full border-2 border-line border-t-accent motion-reduce:animate-none" /> : null}
          {t(state === "loading" ? "pf.previewing" : "pf.noPreview")}
        </span>
      )}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt="" className={`h-full w-full object-contain object-top ${state === "ready" ? "bg-white" : "opacity-0"}`}
        onLoad={() => setState("ready")} onError={() => setState("failed")} />
    </span>
  );
}
