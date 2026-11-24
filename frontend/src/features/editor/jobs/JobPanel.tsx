"use client";

import { useState } from "react";
import { Badge, Button, Progress } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { jobs as jobApi } from "@/lib/api/endpoints";
import { TERMINAL_JOB, type Dataset, type Job } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

const TONE = { queued: "muted", running: "info", succeeded: "ok", failed: "err", cancelled: "muted" } as const;

/** 작업 패널: 실제 단계 진행률 · 상태 · 오류 · 기록 · 취소. */
export function JobPanel({ jobs, datasets, refresh }: { jobs: Job[]; datasets: Dataset[]; refresh: () => Promise<void> }) {
  const { t, tCode, tError, locale } = useI18n();
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);
  const names = new Map(datasets.map((d) => [d.id, d.filename]));

  const cancel = async (job: Job) => {
    setError(null);
    try {
      await jobApi.cancel(job.id);
    } catch (e) {
      setError(e);
    }
    await refresh();
  };

  if (jobs.length === 0) return <p className="p-3 text-[12px] text-muted">{t("jobs.empty")}</p>;
  return (
    <div className="flex flex-col">
      {error ? <p className="px-3 py-1 text-[12px] text-err">{tError(error)}</p> : null}
      <ul className="divide-y divide-line">
        {jobs.map((job) => {
          const done = Math.round(job.progress * job.steps.length);
          const finished = TERMINAL_JOB.includes(job.status);
          return (
            <li key={job.id} className="flex flex-col gap-1 px-3 py-1.5 text-[12px]">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{job.kind === "validate" ? t("jobs.kind.validate") : job.kind === "analysis" ? t("jobs.kind.analysis") : job.kind === "render" ? t("jobs.kind.render") : job.kind === "simulation" ? t("jobs.kind.simulation") : job.kind}</span>
                <span className="min-w-0 flex-1 truncate text-muted">{job.dataset_id ? (names.get(job.dataset_id) ?? `#${job.dataset_id}`) : ""}</span>
                <Badge tone={TONE[job.status]}>{t(`jobs.status.${job.status}` as MessageKey)}</Badge>
                {job.cancel_requested && !finished ? <Badge tone="warn">{t("jobs.cancelRequested")}</Badge> : null}
                <span className="num text-[11px] text-muted">{formatDate(job.created_at, locale)}</span>
                {!finished && !job.cancel_requested ? (
                  <Button variant="danger" title={t("jobs.cancelNote")} onClick={() => void cancel(job)}>
                    {t("jobs.cancel")}
                  </Button>
                ) : null}
                <Button variant="ghost" onClick={() => setOpen(open === job.id ? null : job.id)}>
                  {t("jobs.log")}
                </Button>
              </div>
              <Progress
                value={job.progress}
                label={`${t("jobs.progress", { done, total: job.steps.length })}${job.step && !finished ? ` · ${t(`step.${job.step}` as MessageKey)}` : ""}`}
              />
              {job.error ? <p className="text-[11px] text-err">{tCode("issue", job.error.code, job.error.params)}</p> : null}
              {open === job.id ? <pre className="max-h-40 overflow-auto rounded bg-bg p-2 text-[11px] text-muted">{job.log.join("\n")}</pre> : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
