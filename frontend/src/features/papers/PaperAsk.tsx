"use client";

import { useState } from "react";
import { Badge, Button, Notice } from "@/components/ui";
import { CostApprovalDialog } from "@/features/costs/CostApprovalDialog";
import { projectGate, type PolicyGate } from "@/features/costs/policyGate";
import { useI18n } from "@/i18n/I18nProvider";
import { rag } from "@/lib/api/endpoints";
import type { CostJob, RagAnswer, RagIndex } from "@/lib/api/types";

/**
 * 논문에 묻기: ① PDF 색인(이 컴퓨터, 무료) ② 질문 → 요금 확인 → 승인 창(처음이면 제출처 규정 확인 포함) ③ 답 · 인용 확인 · 참고한 쪽.
 * 인용마다 PDF 원문에서 찾았는지 표시하고, 하나라도 못 찾으면 답 전체에 경고를 붙인다. 승인 없이는 서버가 모델을 부르지 않는다.
 */
export function PaperAsk({ projectId, file }: { projectId: () => Promise<number>; file: File | null }) {
  const { t, tError } = useI18n();
  const [indexed, setIndexed] = useState<{ file: File; info: RagIndex } | null>(null);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState<{ project: number; job: CostJob; gate: PolicyGate | null } | null>(null);
  const [answers, setAnswers] = useState<RagAnswer[]>([]);
  const [busy, setBusy] = useState<"index" | "ask" | null>(null);
  const [error, setError] = useState<unknown>(null);
  const ready = indexed !== null && indexed.file === file;

  const buildIndex = async () => {
    if (!file) return;
    setBusy("index");
    setError(null);
    try {
      setIndexed({ file, info: await rag.index(file) });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const estimate = async () => {
    if (!ready) return;
    setBusy("ask");
    setError(null);
    try {
      const project = await projectId();
      const est = await rag.estimate(project, indexed.info.sha256, question);
      setPending({ project, job: est.cost_job, gate: await projectGate(project, "ai_text_assist") });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const ask = async (approved: CostJob) => {
    if (!pending || !ready) return;
    setBusy("ask");
    try {
      const answer = await rag.ask(pending.project, indexed.info.sha256, question, approved.id);
      setAnswers((list) => [answer, ...list]);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="flex flex-col gap-2 rounded border border-line p-3 text-[12px]">
      <h2 className="font-semibold">{t("rag.title")}</h2>
      <p className="text-[11px] text-muted">{t("rag.about")}</p>
      {!file ? <p className="text-[11px] text-muted">{t("rag.needPdf")}</p> : null}
      {file && !ready ? (
        <Button className="self-start" disabled={busy !== null} onClick={() => void buildIndex()}>
          {busy === "index" ? t("rag.indexing") : t("rag.index")}
        </Button>
      ) : null}
      {ready ? (
        <>
          <p className="text-[11px] text-muted">{t("rag.indexed", { pages: indexed.info.pages, chunks: indexed.info.chunks })}</p>
          <label className="flex flex-col gap-1">
            <span>{t("rag.question")}</span>
            <textarea className="rounded border border-line bg-transparent p-2" rows={2} maxLength={500} value={question}
              placeholder={t("rag.placeholder")} onChange={(e) => setQuestion(e.target.value)} />
          </label>
          <Button variant="primary" className="self-start" disabled={busy !== null || !question.trim()} onClick={() => void estimate()}>
            {busy === "ask" ? t("rag.asking") : t("rag.ask")}
          </Button>
        </>
      ) : null}
      {pending ? (
        <CostApprovalDialog job={pending.job} gate={pending.gate} onClose={() => setPending(null)}
          onApproved={(approved) => { setPending(null); void ask(approved); }} />
      ) : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {answers.map((a) => (
        <div key={a.id} className="flex flex-col gap-1 rounded border border-line p-2">
          <div className="font-medium">{a.question}</div>
          {a.citations.length === 0 ? <Badge tone="warn">{t("rag.noQuotes")}</Badge>
            : <Badge tone={a.grounded ? "ok" : "warn"}>{a.grounded ? t("rag.grounded") : t("rag.notGrounded")}</Badge>}
          <p className="whitespace-pre-wrap">{a.answer}</p>
          {a.citations.map((c, i) => (
            <blockquote key={i} className="border-l-2 border-line pl-2 text-[11px]">
              “{c.quote}” <span className="text-muted">{t("rag.page", { page: c.page })}</span>{" "}
              <Badge tone={c.verified ? "ok" : "err"}>{c.verified ? t("rag.verified") : t("rag.unverified")}</Badge>
            </blockquote>
          ))}
          <div className="text-[11px] text-muted">{t("rag.sources", { pages: a.sources.join(", ") })} · {a.model}</div>
        </div>
      ))}
    </section>
  );
}
