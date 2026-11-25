"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ConfirmDialog } from "@/components/Dialog";
import { Badge, Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { jobs as jobApi, projects as projectApi, renders as renderApi, system } from "@/lib/api/endpoints";
import type { Capabilities, Job, ProjectSummary, Render, RenderStats } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

const POLL_MS = 1500;
const TONE = { processing: "info", ready: "ok", failed: "err", cancelled: "muted" } as const;

function bytes(n: number): string {
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** 렌더 측정 한 줄: 엔진 · 장치 · 프레임당 시간(첫 프레임 따로) · 최대 메모리. */
function StatsLine({ stats }: { stats: RenderStats }) {
  const { t } = useI18n();
  const f = stats.frame_seconds;
  const device = stats.device === "GPU_OPENGL" ? "GPU (OpenGL)" : (stats.device ?? "—");
  const names = stats.devices.length ? ` (${stats.devices.join(", ")})` : "";
  return (
    <p className="num text-[11px] text-muted">
      {t("render.stats", {
        engine: stats.engine === "eevee" ? "Eevee" : "Cycles",
        device: `${device}${names}`,
        first: f ? f.first.toFixed(2) : "—",
        rest: f?.rest_mean != null ? f.rest_mean.toFixed(2) : "—",
        peak: stats.peak_memory_mb != null ? stats.peak_memory_mb.toFixed(0) : "—",
      })}
    </p>
  );
}

/** 렌더 대기열: 서버 렌더(Blender) 목록 · 진행률 · 결과 내려받기 · 취소 · 지우기. */
export function RenderQueue() {
  const { t, tCode, tError, locale } = useI18n();
  const [list, setList] = useState<Render[]>([]);
  const [jobs, setJobs] = useState<Record<number, Job>>({});
  const [names, setNames] = useState<Record<number, string>>({});
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [deleting, setDeleting] = useState<Render | null>(null);

  const load = useCallback(async () => {
    try {
      const renders = await renderApi.list();
      setList(renders);
      const running = renders.filter((r) => r.status === "processing" && r.job_id);
      const found = await Promise.all(running.map((r) => jobApi.get(r.job_id!)));
      setJobs(Object.fromEntries(found.map((j) => [j.id, j])));
      setError(null);
    } catch (e) {
      setError(e);
    }
  }, []);

  useEffect(() => {
    void load();
    void projectApi.list().then((ps: ProjectSummary[]) => setNames(Object.fromEntries(ps.map((p) => [p.id, p.name]))), () => undefined);
    void system.capabilities().then(setCapabilities, () => undefined);
  }, [load]);

  const active = list.some((r) => r.status === "processing");
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, load]);

  const issue = (code: string, params: Record<string, unknown> = {}) => tCode("issue", code, params);
  const tool = capabilities?.render;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-3 p-4 text-[13px]">
      <h1 className="text-[16px] font-semibold">{t("nav.render")}</h1>
      <p className="text-[12px] text-muted">{t("render.queueNote")}</p>
      {tool ? (
        <p className="num text-[11px] text-muted">
          {tool.available ? t("render.tools", { blender: tool.blender ?? "—", ffmpeg: tool.ffmpeg ?? "—" }) : t("render.unavailable")}
        </p>
      ) : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {list.length === 0 ? <p className="text-muted">{t("render.empty")}</p> : null}
      <ul className="flex flex-col gap-2">
        {list.map((r) => {
          const job = r.job_id ? jobs[r.job_id] : undefined;
          const progress = r.status === "ready" ? 1 : (job?.progress ?? 0);
          const s = r.settings;
          return (
            <li key={r.id} className="flex flex-col gap-1 rounded border border-line bg-panel p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="num font-semibold">#{r.id}</span>
                <Badge tone={TONE[r.status]}>{t(`render.status.${r.status}` as MessageKey)}</Badge>
                <Link className="text-accent hover:underline" href={`/projects/${r.project_id}?panel=timeline`}>
                  {names[r.project_id] ?? `#${r.project_id}`}
                </Link>
                <span className="num text-[11px] text-muted">{formatDate(r.created_at, locale)}</span>
                <span className="ml-auto flex gap-1">
                  {r.status === "processing" && r.job_id ? <Button onClick={() => void jobApi.cancel(r.job_id!).then(load)}>{t("jobs.cancel")}</Button> : null}
                  {r.status !== "processing" ? (
                    <Button variant="ghost" onClick={() => setDeleting(r)}>
                      {t("common.delete")}
                    </Button>
                  ) : null}
                </span>
              </div>
              <div className="num text-[11px] text-muted">
                {t("render.summary", {
                  resolution: r.report ? `${r.report.width} × ${r.report.height}` : s.resolution,
                  output: s.still ? `${s.output.toUpperCase()} (1)` : s.output.toUpperCase(),
                  frames: r.report?.frames ?? "—",
                  fps: r.report?.fps ?? s.fps ?? "—",
                  samples: s.samples,
                  shading: t(`render.shade.${s.shading}` as MessageKey),
                })}
              </div>
              {r.status === "processing" ? (
                <div className="flex items-center gap-2">
                  <div className="h-1.5 flex-1 overflow-hidden rounded bg-line">
                    <div className="h-full bg-accent" style={{ width: `${Math.round(progress * 100)}%` }} />
                  </div>
                  <span className="num text-[11px] text-muted">
                    {Math.round(progress * 100)}% {job?.step ? `· ${t(`step.${job.step}` as MessageKey)}` : ""}
                  </span>
                </div>
              ) : null}
              {r.error ? <Notice tone="error">{issue(r.error.code, r.error.params)}</Notice> : null}
              {(r.report?.warnings ?? []).map((w, i) => (
                <Notice key={i} tone="warning">
                  {issue(w.code, w.params)}
                </Notice>
              ))}
              {r.outputs.length ? (
                <div className="flex flex-wrap gap-2">
                  {r.outputs.map((o) => (
                    <a key={o.filename} className="rounded border border-line px-2 py-1 text-accent hover:underline" href={renderApi.fileUrl(r.id, o.filename)} download>
                      ⤓ {t(`render.output.${o.kind}` as MessageKey)} · {o.filename} · {bytes(o.size)}
                    </a>
                  ))}
                </div>
              ) : null}
              {r.report?.render_stats ? <StatsLine stats={r.report.render_stats} /> : null}
              {r.report?.cloud ? (
                <div className="text-[11px] text-muted">
                  {t("render.cloudRun")}
                  <code className="mt-0.5 block rounded bg-bg px-1.5 py-1 font-mono break-all text-ink">{r.report.cloud.command}</code>
                </div>
              ) : null}
              {r.report ? (
                <details className="text-[11px] text-muted">
                  <summary>{t("render.method")}</summary>
                  <p>{t("render.methodText", { pieces: r.report.pieces, triangles: r.report.triangles, pixel: r.report.pixel_size.toPrecision(3) })}</p>
                  {r.report.encoding ? <p>{r.report.encoding}</p> : null}
                </details>
              ) : null}
            </li>
          );
        })}
      </ul>
      {deleting ? (
        <ConfirmDialog
          danger
          message={t("render.confirmDelete", { id: deleting.id })}
          confirmLabel={t("common.delete")}
          onClose={() => setDeleting(null)}
          onConfirm={() => {
            const target = deleting;
            setDeleting(null);
            void renderApi.remove(target.id).then(load, setError);
          }}
        />
      ) : null}
    </div>
  );
}
