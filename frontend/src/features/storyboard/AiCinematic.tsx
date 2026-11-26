"use client";

import { useCallback, useEffect, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { cinematic, renders, type CinematicRunState } from "@/lib/api/endpoints";
import type { CostJob, RenderSettings, Storyboard } from "@/lib/api/types";
import { CostApprovalDialog } from "@/features/costs/CostApprovalDialog";
import { projectGate, type PolicyGate } from "@/features/costs/policyGate";

const RESOLUTION = "1080p" as const;

/** 참고 그림: 시네마틱 연출 · 자막 없음 · 잡음 제거 없음. AI 가 1080p 로 다시 그리므로 작고 빠르게(640×360 · 표본 24, CPU 로 한 장 1분 안팎). */
function referenceStill(time: number): RenderSettings {
  return {
    resolution: "custom", width: 640, height: 360, output: "png", still: true, time, fps: null, duration: null, samples: 24,
    shading: "lit", shadows: "soft", anti_aliasing: "standard", denoise: false, transparent: false, projection: "perspective",
    engine: "cycles", device: "auto", target: "local", look: "cinematic", captions: false, profile: "custom", start: 0,
  };
}

async function renderStill(projectId: number, time: number): Promise<number> {
  const job = await renders.start(projectId, referenceStill(time));
  let status = job.render.status;
  while (status === "processing") {
    await new Promise((r) => setTimeout(r, 3000));
    status = (await renders.get(job.render.id)).status;
  }
  if (status !== "ready") throw new Error(`render ${job.render.id}: ${status}`);
  return job.render.id;
}

/**
 * 시네마틱 방향을 AI 영상(Gemini)으로: 견적(무료) → 확인 창 하나(요금 · 처음이면 제출처 규정) →
 * 장면마다 Blender 참고 그림(내 컴퓨터, 무료) → AI 토막 만들기 · 이어 붙이기(서버가 뒤에서) → 바로 재생.
 */
export function AiCinematic({ projectId, storyboard }: { projectId: number; storyboard: Storyboard }) {
  const { t, tError } = useI18n();
  const [ask, setAsk] = useState<{ job: CostJob; gate: PolicyGate | null; clips: { still_time: number }[] } | null>(null);
  const [stills, setStills] = useState<{ done: number; total: number } | null>(null);
  const [run, setRun] = useState<CinematicRunState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const refresh = useCallback(async () => {
    const list = await cinematic.runs(projectId);
    setRun(list[0] ?? null);
    return list[0] ?? null;
  }, [projectId]);

  useEffect(() => {
    refresh().catch(() => undefined);
  }, [refresh]);

  useEffect(() => {
    if (!run || run.state === "done" || run.state === "failed") return;
    const timer = window.setInterval(() => void refresh().catch(() => undefined), 5000);
    return () => window.clearInterval(timer);
  }, [run, refresh]);

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const est = await cinematic.estimate(projectId, storyboard, RESOLUTION);
      const gate = await projectGate(projectId, "ai_video");
      // 같은 사양을 이미 승인했으면(중간에 멈췄다가 다시 시작) 창을 다시 띄우지 않고 이어서
      if (est.cost_job.job_status === "approved" && !gate) void go(est.cost_job, est.clips);
      else setAsk({ job: est.cost_job, gate, clips: est.clips });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const go = async (job: CostJob, clips: { still_time: number }[]) => {
    setBusy(true);
    setError(null);
    try {
      const ids: number[] = [];
      setStills({ done: 0, total: clips.length });
      for (const clip of clips) {
        ids.push(await renderStill(projectId, clip.still_time));
        setStills({ done: ids.length, total: clips.length });
      }
      setStills(null);
      setRun(await cinematic.run(projectId, storyboard, RESOLUTION, job.id, ids));
    } catch (e) {
      setError(e);
      setStills(null);
    } finally {
      setBusy(false);
    }
  };

  const working = busy || (run !== null && (run.state === "generating" || run.state === "assembling"));
  return (
    <div className="flex flex-col gap-1 rounded border border-accent/40 p-2">
      <Button variant="primary" disabled={working} onClick={() => void start()}>
        {t("story.aiCinematic")}
      </Button>
      <p className="text-[11px] text-muted">{t("story.aiCinematicNote")}</p>
      {stills ? <Notice tone="info">{t("story.aiStills", { done: stills.done, total: stills.total })}</Notice> : null}
      {run?.state === "generating" ? <Notice tone="info">{t("story.aiRun", { done: run.done, total: run.total, cost: `$${run.cost_so_far.toFixed(2)}` })}</Notice> : null}
      {run?.state === "assembling" ? <Notice tone="info">{t("story.aiAssembling")}</Notice> : null}
      {run?.state === "failed" ? <Notice tone="error">{t("story.aiFailedRun", { message: run.message })}</Notice> : null}
      {run?.state === "done" && run.media_id ? (
        <>
          <video className="w-full rounded" controls src={cinematic.videoUrl(projectId, run.media_id)} />
          <a className="text-accent underline" href={cinematic.videoUrl(projectId, run.media_id)} download>
            {t("story.aiDownload", { cost: `$${run.cost_so_far.toFixed(2)}` })}
          </a>
        </>
      ) : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {ask ? (
        <CostApprovalDialog
          job={ask.job}
          gate={ask.gate}
          onClose={() => setAsk(null)}
          onApproved={(job) => {
            const clips = ask.clips;
            setAsk(null);
            void go(job, clips);
          }}
        />
      ) : null}
    </div>
  );
}
