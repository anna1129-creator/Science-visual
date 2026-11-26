"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { papers } from "@/lib/api/endpoints";
import type { LibraryPaper, PaperRead } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

/**
 * 논문 보관함(모든 프로젝트 · 모드 공통): 한 번 AI 로 읽은 논문의 값 · 쪽 · 인용 · 확인 여부를 다시 본다. 다시 보는 데 돈이 들지 않는다.
 * onUse 가 있으면 줄거리가 있는 읽기에 "이 결과 쓰기" 단추를 보여 준다(논문 → 영상 화면).
 */
export function PaperLibrary({ onUse, compact = false }: { onUse?: (read: PaperRead) => void; compact?: boolean }) {
  const { t, tError, locale } = useI18n();
  const [list, setList] = useState<LibraryPaper[] | null>(null);
  const [open, setOpen] = useState<{ sha: string; read: PaperRead } | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    papers.library().then(setList, setError);
  }, []);

  const show = async (sha: string, id: string) => {
    setError(null);
    try {
      setOpen({ sha, read: await papers.read(sha, id) });
    } catch (e) {
      setError(e);
    }
  };

  if (error) return <Notice tone="error">{tError(error)}</Notice>;
  if (!list) return <p className="p-2 text-[11px] text-muted">{t("common.loading")}</p>;
  return (
    <div className={`flex flex-col gap-2 text-[12px] ${compact ? "p-2" : ""}`}>
      <p className="text-[11px] text-muted">{t("paper.libraryAbout")}</p>
      {list.length === 0 ? <p className="text-[11px] text-muted">{t("paper.libraryEmpty")}</p> : null}
      {list.map((paper) => (
        <div key={paper.sha256} className="flex flex-col gap-1 rounded border border-line p-2">
          <div className="font-medium" title={paper.file}>{paper.title}</div>
          <div className="text-[11px] text-muted">{paper.file} · {t("paper.pagesCount", { pages: paper.pages })}</div>
          {paper.reads.map((r) => (
            <div key={r.id} className="flex flex-wrap items-center gap-1 text-[11px]">
              <Badge tone="info">{t(`paper.kind.${r.kind}` as never) || r.kind}</Badge>
              <span className="text-muted">
                {formatDate(r.created_at, locale)} · {r.model ?? "?"} · {r.cost_usd === null ? "?" : `$${r.cost_usd.toFixed(3)}`}
              </span>
              <span>{t("paper.readCounts", { values: r.values_count, verified: r.verified_count })}</span>
              <Button className="ml-auto" onClick={() => void show(paper.sha256, r.id)}>
                {t("paper.showRead")}
              </Button>
            </div>
          ))}
          {open && open.sha === paper.sha256 ? (
            <div className="flex flex-col gap-1 border-t border-line pt-1">
              <table className="w-full text-[11px]">
                <thead>
                  <tr className="text-left text-muted">
                    <th>{t("paper.colField")}</th>
                    <th>{t("paper.colValue")}</th>
                    <th>{t("paper.colBasis")}</th>
                    <th>{t("paper.colQuote")}</th>
                  </tr>
                </thead>
                <tbody>
                  {open.read.result.values.map((v, i) => (
                    <tr key={i} className="border-t border-line align-top">
                      <td>{v.field}</td>
                      <td className="num">{v.value === null ? "—" : `${v.value} ${v.unit}`}</td>
                      <td>{t(`paper.basis.${v.basis}`)}</td>
                      <td>
                        {v.quote ? <span className="text-muted">“{v.quote}”</span> : null}{" "}
                        {v.quote ? (v.verified ? <Badge tone="ok">{t("paper.verified", { page: v.verified_page ?? "?" })}</Badge> : <Badge tone="warn">{t("paper.quoteUnverified")}</Badge>) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {open.read.result.steps.length ? (
                <ol className="list-decimal pl-5 text-[11px]">
                  {open.read.result.steps.map((s) => (
                    <li key={s.order}>{s.name}{s.conditions ? ` — ${s.conditions}` : ""}</li>
                  ))}
                </ol>
              ) : null}
              {onUse && open.read.result.storyboard ? (
                <div>
                  <Button variant="primary" onClick={() => onUse(open.read)}>{t("paper.useRead")}</Button>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}
