"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Notice, Select, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { cinematic, renders, type CinematicClip, type CinematicOptions, type CinematicRunState, type MusicMood } from "@/lib/api/endpoints";
import type { CostJob, Look, RenderSettings, Storyboard } from "@/lib/api/types";
import { CostApprovalDialog } from "@/features/costs/CostApprovalDialog";
import { projectGate, type PolicyGate } from "@/features/costs/policyGate";

const RESOLUTION = "1080p" as const;
const DEFAULT_OPTIONS: CinematicOptions = { label: false, titles: true, transition: "fade", music: null, sfx: false };
const MOODS: MusicMood[] = ["ambient", "space_drone", "nebula", "warm_pad", "tension", "quiet"];

/** 참고 그림: 줄거리의 배경 틀(다큐 틀, 서버가 정함) · 자막 없음 · 잡음 제거(AI 참고용이라 PREVIEW 표시 없음), 640×360 · 표본 24(CPU 로 한 장 1분 안팎). */
function referenceStill(time: number, look: Look): RenderSettings {
  return {
    resolution: "custom", width: 640, height: 360, output: "png", still: true, time, fps: null, duration: null, samples: 24,
    shading: "lit", shadows: "soft", anti_aliasing: "standard", denoise: true, transparent: false, projection: "perspective",
    engine: "cycles", device: "auto", target: "local", look, captions: false, profile: "custom", start: 0, purpose: "ai_reference",
  };
}

async function renderStill(projectId: number, time: number, look: Look): Promise<number> {
  const job = await renders.start(projectId, referenceStill(time, look));
  let status = job.render.status;
  while (status === "processing") {
    await new Promise((r) => setTimeout(r, 3000));
    status = (await renders.get(job.render.id)).status;
  }
  if (status !== "ready") throw new Error(`render ${job.render.id}: ${status}`);
  return job.render.id;
}

type Ask = { job: CostJob; gate: PolicyGate | null; then: (job: CostJob) => void };

/**
 * 시네마틱 방향을 AI 영상(Gemini)으로. 지식채널e 같은 차분한 다큐에, 3D 렌더가 못 하는 것(크기를 넘나드는 이동 · 용액 속 입자 · 단계 사이 변화)을 담는다.
 * ① 연출 보기(무료 견적: 장면별 카메라 움직임 · 프롬프트 · 요금, 고칠 수 있음) → ② 확인 창 하나 → 참고 그림(무료) → 토막 · 이어 붙이기
 * ③ 완성 뒤: 다시 이어 붙이기(무료: 제목 · AI 표시 · 전환), 장면 하나만 다시 만들기(그 장면 값만).
 */
export function AiCinematic({ projectId, storyboard }: { projectId: number; storyboard: Storyboard | null }) {
  const { t, tError } = useI18n();
  const [plan, setPlan] = useState<{ clips: CinematicClip[]; usd: number; seconds: number } | null>(null);
  const [prompts, setPrompts] = useState<string[]>([]);
  const [options, setOptions] = useState<CinematicOptions>(DEFAULT_OPTIONS);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [stills, setStills] = useState<{ done: number; total: number } | null>(null);
  const [run, setRun] = useState<CinematicRunState | null>(null);
  const [redo, setRedo] = useState<{ index: number; prompt: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const refresh = useCallback(async () => {
    const list = await cinematic.runs(projectId);
    setRun(list[0] ?? null);
    if (list[0]?.options) setOptions(list[0].options);
    return list[0] ?? null;
  }, [projectId]);

  useEffect(() => {
    refresh().catch(() => undefined);
  }, [refresh]);

  const working = busy || (run !== null && ["generating", "assembling", "regenerating"].includes(run.state));
  useEffect(() => {
    if (!run || !["generating", "assembling", "regenerating"].includes(run.state)) return;
    const timer = window.setInterval(() => void refresh().catch(() => undefined), 5000);
    return () => window.clearInterval(timer);
  }, [run, refresh]);

  const act = async (job: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await job();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const show = () =>
    act(async () => {
      const est = await cinematic.estimate(projectId, storyboard, RESOLUTION);
      setPlan({ clips: est.clips, usd: est.cost.usd, seconds: est.cost.seconds });
      setPrompts(est.clips.map((c) => c.prompt));
    });

  const make = () =>
    act(async () => {
      if (!plan) return;
      const edited = prompts.map((p, i) => (p.trim() === plan.clips[i].prompt.trim() ? "" : p));
      const custom = edited.some((p) => p) ? edited : null;
      const est = await cinematic.estimate(projectId, storyboard, RESOLUTION, custom);
      const gate = await projectGate(projectId, "ai_video");
      const go = (job: CostJob) => void start(job, est.clips, custom, est.look);
      if (est.cost_job.job_status === "approved" && !gate) go(est.cost_job);
      else setAsk({ job: est.cost_job, gate, then: go });
    });

  const start = (job: CostJob, clips: CinematicClip[], custom: string[] | null, look: Look) =>
    act(async () => {
      const ids: number[] = [];
      setStills({ done: 0, total: clips.length });
      try {
        for (const clip of clips) {
          ids.push(await renderStill(projectId, clip.still_time, look));
          setStills({ done: ids.length, total: clips.length });
        }
      } finally {
        setStills(null);
      }
      setRun(await cinematic.run(projectId, storyboard, RESOLUTION, job.id, ids, custom, options));
      setPlan(null);
    });

  const reassemble = () => act(async () => { if (run) setRun(await cinematic.reassemble(projectId, run.id, options)); });

  const regenerate = () =>
    act(async () => {
      if (!run || !redo) return;
      const est = await cinematic.clipEstimate(projectId, run.id, redo.index, redo.prompt);
      const gate = await projectGate(projectId, "ai_video");
      const index = redo.index;
      const prompt = redo.prompt;
      setAsk({ job: est.cost_job, gate, then: (job) => void act(async () => { setRun(await cinematic.clipRegenerate(projectId, run.id, index, prompt, job.id)); setRedo(null); }) });
    });

  const optionRow = (
    <div className="flex flex-wrap items-center gap-2 text-[11px]">
      <Toggle label={t("cine.optLabel")} checked={options.label} onChange={(label) => setOptions((o) => ({ ...o, label }))} />
      <Toggle label={t("cine.optTitles")} checked={options.titles} onChange={(titles) => setOptions((o) => ({ ...o, titles }))} />
      <Toggle label={t("cine.optFade")} checked={options.transition === "fade"} onChange={(on) => setOptions((o) => ({ ...o, transition: on ? "fade" : "cut" }))} />
      <label className="flex items-center gap-1">
        <span className="text-muted">{t("cine.music")}</span>
        <Select value={options.music ?? ""} onChange={(e) => setOptions((o) => ({ ...o, music: (e.target.value || null) as MusicMood | null }))}>
          <option value="">{t("cine.musicNone")}</option>
          {MOODS.map((m) => <option key={m} value={m}>{t(`cine.music.${m}` as never)}</option>)}
        </Select>
      </label>
      <Toggle label={t("cine.sfx")} checked={!!options.sfx} onChange={(sfx) => setOptions((o) => ({ ...o, sfx }))} />
      {options.music || options.sfx ? <span className="text-muted">{t("cine.musicNote")}</span> : null}
    </div>
  );

  return (
    <div className="flex flex-col gap-1 rounded border border-accent/40 p-2 text-[12px]">
      {!plan ? (
        <Button variant="primary" disabled={working} onClick={() => void show()}>{t("cine.show")}</Button>
      ) : null}
      <p className="text-[11px] text-muted">{t("cine.about")}</p>

      {plan ? (
        <div className="flex flex-col gap-1">
          <div className="font-semibold">{t("cine.plan", { count: plan.clips.length, seconds: plan.seconds, usd: plan.usd.toFixed(2) })}</div>
          {plan.clips.map((c, i) => (
            <details key={c.index} className="rounded border border-line p-1.5">
              <summary className="cursor-pointer">
                <span className="num text-muted">{i + 1}.</span> {c.title} · <span className="num">{c.seconds}s</span> · <Badge tone="info">{t(`cine.move.${c.move}`)}</Badge>
                {prompts[i] !== c.prompt ? <Badge tone="warn">{t("cine.edited")}</Badge> : null}
              </summary>
              <textarea className="mt-1 min-h-[120px] w-full rounded border border-line bg-bg p-1 font-mono text-[11px]" maxLength={4000}
                value={prompts[i] ?? ""} onChange={(e) => setPrompts((list) => list.map((p, k) => (k === i ? e.target.value : p)))} />
              <button type="button" className="text-[11px] text-muted hover:text-ink" onClick={() => setPrompts((list) => list.map((p, k) => (k === i ? c.prompt : p)))}>{t("cine.resetPrompt")}</button>
            </details>
          ))}
          {optionRow}
          <div className="flex gap-1">
            <Button variant="primary" disabled={working} onClick={() => void make()}>{t("cine.make")}</Button>
            <Button onClick={() => setPlan(null)}>{t("common.cancel")}</Button>
          </div>
          <p className="text-[11px] text-muted">{t("cine.editNote")}</p>
        </div>
      ) : null}

      {stills ? <Notice tone="info">{t("story.aiStills", { done: stills.done, total: stills.total })}</Notice> : null}
      {run?.state === "generating" ? <Notice tone="info">{t("story.aiRun", { done: run.done, total: run.total, cost: `$${run.cost_so_far.toFixed(2)}` })}</Notice> : null}
      {run?.state === "regenerating" ? <Notice tone="info">{t("cine.regenerating")}</Notice> : null}
      {run?.state === "assembling" ? <Notice tone="info">{t("story.aiAssembling")}</Notice> : null}
      {run?.state === "failed" ? <Notice tone="error">{t("story.aiFailedRun", { message: run.message })}</Notice> : null}

      {run?.media_id && run.state !== "generating" ? (
        <div className="flex flex-col gap-1">
          <video key={run.media_id} className="w-full rounded" controls src={cinematic.videoUrl(projectId, run.media_id)} />
          <a className="text-accent underline" href={cinematic.videoUrl(projectId, run.media_id)} download>
            {t("story.aiDownload", { cost: `$${run.cost_so_far.toFixed(2)}` })}
          </a>
          <div className="mt-1 font-semibold">{t("cine.editTitle")}</div>
          {optionRow}
          <div>
            <Button disabled={working} onClick={() => void reassemble()}>{t("cine.reassemble")}</Button>
          </div>
          {(run.clips ?? []).map((c) => (
            <div key={c.index} className="flex flex-col gap-1 border-t border-line pt-1">
              <div className="flex items-center gap-1">
                <span className="num text-muted">{c.index + 1}.</span>
                <span className="min-w-0 flex-1 truncate">{c.title}</span>
                <Badge tone="info">{t(`cine.move.${c.move}`)}</Badge>
                <Button disabled={working} onClick={() => setRedo(redo?.index === c.index ? null : { index: c.index, prompt: c.prompt })}>{t("cine.redoOne")}</Button>
              </div>
              {redo?.index === c.index ? (
                <div className="flex flex-col gap-1">
                  <textarea className="min-h-[110px] w-full rounded border border-line bg-bg p-1 font-mono text-[11px]" maxLength={4000}
                    value={redo.prompt} onChange={(e) => setRedo({ index: c.index, prompt: e.target.value })} />
                  <div className="flex gap-1">
                    <Button variant="primary" disabled={working} onClick={() => void regenerate()}>{t("cine.redoGo")}</Button>
                    <Button onClick={() => setRedo(null)}>{t("common.cancel")}</Button>
                  </div>
                </div>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}

      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {ask ? (
        <CostApprovalDialog
          job={ask.job}
          gate={ask.gate}
          onClose={() => setAsk(null)}
          onApproved={(job) => {
            const then = ask.then;
            setAsk(null);
            then(job);
          }}
        />
      ) : null}
    </div>
  );
}
