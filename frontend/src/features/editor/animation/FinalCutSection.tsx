"use client";

import { useCallback, useEffect, useState } from "react";
import { Button, Field, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { url } from "@/lib/api/client";
import { AiTaskButton } from "@/features/costs/AiTaskButton";
import { editorGate } from "@/features/costs/policyGate";
import { finalCut, renders, runpod } from "@/lib/api/endpoints";
import type { FinalStatus, GpuRun, Render } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";

/**
 * 최종 영상: GPU 서버가 그린 frames zip 을 넣으면 전체 영상의 제자리에 들어간다(부분 다시 렌더는 그 자리만 바뀜).
 * 빠진 프레임이 없으면 [영상 묶기]로 4K mp4 를 만든다.
 */
export function FinalCutSection({ projectId }: { projectId: number }) {
  const { t, tError } = useI18n();
  const [status, setStatus] = useState<FinalStatus | null>(null);
  const [packages, setPackages] = useState<Render[]>([]);
  const [renderId, setRenderId] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [state, list] = await Promise.all([finalCut.status(projectId), renders.list(projectId)]);
    setStatus(state);
    const usable = list.filter((r) => r.settings.target === "cloud_package" && r.status === "ready" && !r.settings.still);
    setPackages(usable);
    setRenderId((id) => id ?? usable[0]?.id ?? null);
  }, [projectId]);

  useEffect(() => {
    refresh().catch(setError);
  }, [refresh]);

  const act = async (job: () => Promise<string | null>) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      setMessage(await job());
      await refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const seconds = (frame: number) => (status?.fps ? formatNumber(frame / status.fps, 3) : "?");
  const [runs, setRuns] = useState<GpuRun[]>([]);
  const [review, setReview] = useState<Record<string, unknown> | null>(null);
  const active = runs.find((r) => !["done", "failed", "cancelled"].includes(r.state));
  useEffect(() => {
    let alive = true;
    const tick = () => runpod.runs(projectId).then((list) => {
      if (!alive) return;
      setRuns(list);
      if (list.some((r) => r.state === "done")) void refresh();
    }, () => undefined);
    void tick();
    const timer = window.setInterval(tick, 8000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [projectId, refresh]);

  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("final.title")}</h3>
      <p className="text-[11px] text-muted">{t("final.about")}</p>
      <div className="grid gap-2 md:grid-cols-3">
        <Field label={t("final.package")}>
          <Select value={renderId ?? ""} onChange={(e) => setRenderId(Number(e.target.value) || null)}>
            {packages.length === 0 ? <option value="">{t("final.noPackage")}</option> : null}
            {packages.map((r) => (
              <option key={r.id} value={r.id}>
                {t("final.packageItem", {
                  id: r.id,
                  start: formatNumber(r.settings.start ?? 0, 3),
                  frames: r.report?.frames ?? "?",
                  size: `${r.report?.width ?? "?"}×${r.report?.height ?? "?"}`,
                })}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("final.zip")}>
          <input type="file" accept=".zip,application/zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </Field>
        <div className="flex items-end gap-1">
          <Button
            disabled={busy || !file || !renderId}
            onClick={() =>
              void act(async () => {
                const done = await finalCut.importZip(projectId, renderId!, file!);
                return t("final.imported", { count: done.imported, from: seconds(done.first), to: seconds(done.last) });
              })
            }
          >
            {t("final.import")}
          </Button>
        </div>
      </div>
      {status ? (
        <p className="num text-[11px]">
          {t("final.state", { count: status.count, expected: status.expected ?? "?", size: status.width ? `${status.width}×${status.height}` : "—", fps: status.fps ?? "—" })}
          {status.missing.length
            ? ` · ${t("final.missing", { ranges: status.missing.slice(0, 4).map(([a, b]) => `${seconds(a)}–${seconds(b + 1)} s`).join(", ") })}`
            : ""}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" disabled={busy || !status?.count || Boolean(status?.missing.length)} onClick={() => void act(async () => {
          await finalCut.encode(projectId);
          return t("final.encoded");
        })}>
          {busy ? t("final.working") : t("final.encode")}
        </Button>
        {status?.video ? (
          <a className="self-center text-accent underline" href={url(`/projects/${projectId}/final/video.mp4`)}>
            {t("final.download", { mb: formatNumber(status.video.size / 1e6, 3) })}
          </a>
        ) : null}
        <Button disabled={busy || !status?.count} onClick={() => void act(async () => {
          await finalCut.clear(projectId);
          return null;
        })}>
          {t("final.clear")}
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={busy || !renderId || Boolean(active)} onClick={() => void act(async () => {
          await runpod.run(projectId, renderId!);
          setRuns(await runpod.runs(projectId));
          return t("runpod.started");
        })}>
          {t("runpod.run")}
        </Button>
        {active ? (
          <>
            <span className="num text-[11px]">
              {t("runpod.progress", { state: t(`runpod.state.${active.state}`), done: active.frames_done, total: active.frames_total, cost: `$${active.cost_so_far.toFixed(2)}` })}
            </span>
            <Button onClick={() => void runpod.cancel(active.id).then(() => runpod.runs(projectId)).then(setRuns)}>{t("runpod.cancel")}</Button>
          </>
        ) : runs[0] ? (
          <span className="text-[11px] text-muted">
            {t("runpod.last", { state: t(`runpod.state.${runs[0].state}`), cost: `$${runs[0].cost_so_far.toFixed(2)}` })}
            {runs[0].terminated_verified ? ` · ${t("runpod.verified")}` : runs[0].state !== "queued" ? ` · ${t("runpod.notVerified")}` : ""}
            {runs[0].message ? ` · ${runs[0].message}` : ""}
          </span>
        ) : null}
        <AiTaskButton projectId={async () => projectId} task="quality_review" label={t("ai.qualityReview")} payload={{}} disabled={!status?.count} onResult={setReview} gateFor={() => editorGate("ai_text_assist")} />
      </div>
      {review ? (
        <ul className="list-disc pl-5 text-[11px]">
          <li>{String(review.overall ?? "")}</li>
          {((review.items as { frame: number; category: string; problem: string; suggestion: string }[]) ?? []).map((i, k) => (
            <li key={k}>#{i.frame} · {i.category}: {i.problem} → {i.suggestion}</li>
          ))}
        </ul>
      ) : null}
      {message ? <Notice tone="info">{message}</Notice> : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </section>
  );
}
