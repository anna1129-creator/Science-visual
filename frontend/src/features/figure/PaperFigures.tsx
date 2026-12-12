"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { ImageDoc } from "@/features/imageedit/types";
import { paperFigures, papers } from "@/lib/api/endpoints";
import type { LibraryPaper, ProjectSummary } from "@/lib/api/types";
import { LeftOut } from "./LeftOut";
import { ReadPaper, readsParts } from "./ReadPaper";

/** 논문마다 그림으로 그릴 읽기(가장 최근 것). 질문 답변 같은 다른 종류는 뺀다. */
export const drawable = (paper: LibraryPaper) => paper.reads.find((r) => r.kind === "structure");

/** 이 논문으로 이미 만든 그림 가운데 가장 최근 것. */
export const madeFrom = (images: ImageDoc[], sha256: string) =>
  images.filter((d) => d.spec.paper?.sha256 === sha256).sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];

/** 읽은 논문들: 읽은 내용으로 그린 그림을 먼저 보여 주고, 누르면 편집기로 연다(돈이 들지 않음). */
export function PaperFigures({ images, projects, projectFor, onError }: {
  images: ImageDoc[]; projects: ProjectSummary[]; projectFor: () => Promise<number>; onError: (e: unknown) => void;
}) {
  const { t } = useI18n();
  const router = useRouter();
  const [list, setList] = useState<LibraryPaper[] | null>(null);
  const [busy, setBusy] = useState("");

  useEffect(() => {
    papers.library().then(setList, (e) => { setList([]); onError(e); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  /** 논문을 읽은 프로젝트가 남아 있으면 거기에, 없으면 고른 프로젝트에 만든다. */
  const draw = async (sha256: string, read: { id: string; project_id: number }) => {
    setBusy(sha256);
    onError(null);
    try {
      const project = projects.some((p) => p.id === read.project_id) ? read.project_id : await projectFor();
      router.push(`/figure/image/${(await paperFigures.create(sha256, read.id, project)).id}`);
    } catch (e) {
      onError(e);
      setBusy("");
    }
  };

  const shown = (list ?? []).filter(drawable);
  return (
    <section className="flex flex-col gap-3 rounded border border-accent/50 bg-panel p-3">
      <div>
        <h2 className="text-[14px] font-semibold">{t("pf.title")}</h2>
        <p className="text-[12px] text-muted">{t("pf.intro")}</p>
      </div>
      {list === null ? <p className="text-[12px] text-muted">{t("common.loading")}</p> : null}
      {shown.length ? (
        <ul className="grid gap-3 sm:grid-cols-2">
          {shown.map((paper) => {
            const read = drawable(paper)!;
            const made = madeFrom(images, paper.sha256);
            return (
              <li key={paper.sha256} className="flex flex-col gap-2 rounded border border-line p-2">
                <button type="button" disabled={busy !== ""} aria-label={t("pf.open", { title: paper.title })}
                  className="block h-56 overflow-hidden rounded border border-line bg-white hover:border-accent"
                  onClick={() => (made ? router.push(`/figure/image/${made.id}`) : void draw(paper.sha256, read))}>
                  <Preview key={read.id} src={paperFigures.previewUrl(paper.sha256, read.id)} />
                </button>
                <div className="font-medium leading-snug" title={paper.file}>{paper.title}</div>
                {readsParts(read) ? null : <p className="text-[11px] text-muted">{t("pf.oldNote")}</p>}
                <LeftOut notes={read.structure_notes} />
                <div className="mt-auto flex flex-wrap gap-2">
                  {made ? <Button variant="primary" disabled={busy !== ""} onClick={() => router.push(`/figure/image/${made.id}`)}>{t("pf.continue")}</Button> : null}
                  <Button variant={made ? undefined : "primary"} disabled={busy !== ""} onClick={() => void draw(paper.sha256, read)}>
                    {busy === paper.sha256 ? t("pf.drawing") : made ? t("pf.again") : t("pf.edit")}
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
      <ReadPaper projectFor={projectFor} onRead={(sha256, read) => void draw(sha256, read)} />
    </section>
  );
}

/** 미리 보기. 처음 한 번은 서버가 그리는 데 몇 초 걸린다. */
function Preview({ src }: { src: string }) {
  const { t } = useI18n();
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  return (
    <span className="relative block h-full">
      {state === "ready" ? null : (
        <span className="absolute inset-0 grid place-items-center text-[12px] text-neutral-600">{t(state === "loading" ? "pf.drawing" : "pf.noPreview")}</span>
      )}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt="" className={`h-full w-full object-contain object-top ${state === "ready" ? "" : "opacity-0"}`}
        onLoad={() => setState("ready")} onError={() => setState("failed")} />
    </span>
  );
}
