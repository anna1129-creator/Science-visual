"use client";

import { useState } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { aiTasks } from "@/lib/api/endpoints";
import type { CostJob } from "@/lib/api/types";
import { CostApprovalDialog } from "./CostApprovalDialog";

export type AiTask = "summary" | "narration" | "accuracy_check" | "figure_analysis" | "quality_review";

/** Claude 작업 버튼: 요금 확인(비용 작업) → 승인 창(지금까지 쓴 돈 포함) → 실행 → 결과. 승인 없이는 서버가 실행하지 않는다. */
export function AiTaskButton({ projectId, task, label, payload, file, image, disabled, onResult }: {
  projectId: () => Promise<number>;
  task: AiTask;
  label: string;
  payload: Record<string, unknown>;
  file?: File | null;
  image?: File | null;
  disabled?: boolean;
  onResult: (result: Record<string, unknown>) => void;
}) {
  const { t, tError } = useI18n();
  const [job, setJob] = useState<{ project: number; job: CostJob } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const ask = async () => {
    setBusy(true);
    setError(null);
    try {
      const project = await projectId();
      const est = await aiTasks.estimate(project, task, payload, file ?? null, image ?? null);
      setJob({ project, job: est.cost_job });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const run = async (approved: CostJob) => {
    if (!job) return;
    setBusy(true);
    try {
      onResult(await aiTasks.run(job.project, task, payload, approved.id, file ?? null, image ?? null));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className="inline-flex flex-col gap-1">
      <Button disabled={busy || disabled} onClick={() => void ask()}>
        {busy ? t("ai.working") : label}
      </Button>
      {job ? (
        <CostApprovalDialog
          job={job.job}
          onClose={() => setJob(null)}
          onApproved={(approved) => {
            setJob(null);
            void run(approved);
          }}
        />
      ) : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </span>
  );
}
