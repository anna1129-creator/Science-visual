"use client";

import { useRef, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { CostApprovalDialog } from "@/features/costs/CostApprovalDialog";
import { projectGate, type PolicyGate } from "@/features/costs/policyGate";
import { papers } from "@/lib/api/endpoints";
import type { PaperEstimate } from "@/lib/api/types";

/**
 * 새 논문 PDF: 읽기 전에 요금을 보여 주고, 승인해야 AI 로 읽는다. 읽고 나면 그 내용으로 그린 그림이 바로 열린다.
 * 이미 읽은 논문이면 돈을 내지 않고 보관함의 결과로 그린다.
 */
export function ReadPaper({ projectFor, onRead }: {
  projectFor: () => Promise<number>; onRead: (sha256: string, read: { id: string; project_id: number }) => void;
}) {
  const { t, tError } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<"" | "estimate" | "read">("");
  const [error, setError] = useState<unknown>(null);
  const [ask, setAsk] = useState<{ project: number; file: File; estimate: PaperEstimate; gate: PolicyGate | null } | null>(null);

  const read = async (project: number, file: File, job: number, sha256: string | undefined) => {
    setAsk(null);
    setBusy("read");
    try {
      const result = await papers.extract(project, file, "", job);
      if (result.read && sha256) onRead(sha256, result.read);
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  };

  const choose = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    setBusy("estimate");
    try {
      const project = await projectFor();
      const estimate = await papers.estimate(project, file, "");
      if (estimate.previous_read && estimate.sha256) return onRead(estimate.sha256, estimate.previous_read);
      if (estimate.cost_job.job_status === "approved") return await read(project, file, estimate.cost_job.id, estimate.sha256);
      setAsk({ project, file, estimate, gate: await projectGate(project, "ai_text_assist") });
    } catch (e) {
      setError(e);
    } finally {
      setBusy((b) => (b === "estimate" ? "" : b));
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={busy !== ""} onClick={() => input.current?.click()}>
          {busy === "estimate" ? t("paper.estimating") : busy === "read" ? t("pf.reading") : t("pf.readNew")}
        </Button>
        <span className="text-[12px] text-muted">{t("pf.readNewHelp")}</span>
        <input ref={input} type="file" accept="application/pdf,.pdf" className="hidden" onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          void choose(file);
        }} />
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {ask ? (
        <CostApprovalDialog gate={ask.gate} job={ask.estimate.cost_job} onClose={() => setAsk(null)}
          onApproved={(job) => void read(ask.project, ask.file, job.id, ask.estimate.sha256)} />
      ) : null}
    </div>
  );
}
