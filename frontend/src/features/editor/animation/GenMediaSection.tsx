"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { CostApprovalDialog, usd } from "@/features/costs/CostApprovalDialog";
import { useI18n } from "@/i18n/I18nProvider";
import { url } from "@/lib/api/client";
import { genmedia } from "@/lib/api/endpoints";
import type { CostJob, GenMediaIn, GenMediaItem } from "@/lib/api/types";
import { saveScene } from "../state/useAutosave";
import { useEditor } from "../state/store";

/**
 * AI 영상 · 이미지(Gemini): 배경 · 전환 · 표지용만. 과학 구조는 Blender 로 그린다.
 * 요금 확인 → 승인 창 → 만들기. 'AI 영상 · 그림 금지' 제출처에서는 서버가 막는다.
 */
export function GenMediaSection({ projectId }: { projectId: number }) {
  const { t, tError } = useI18n();
  const [form, setForm] = useState<GenMediaIn>({ kind: "video", prompt: "", seconds: 6, resolution: "720p", aspect: "16:9", size: "2K" });
  const [items, setItems] = useState<GenMediaItem[]>([]);
  const [job, setJob] = useState<CostJob | null>(null);
  const [level, setLevel] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [keyOk, setKeyOk] = useState<boolean | null>(null);
  // 제출처를 고르면 잠금: 워터마크(SynthID)가 든 결과가 생기지 않게(서버도 409)
  const venue = useEditor((s) => s.scene.publication?.venue ?? null);

  const load = useCallback(() => genmedia.list(projectId).then(setItems, setError), [projectId]);
  useEffect(() => {
    void load();
    genmedia.status().then((s) => setKeyOk(s.key_configured), () => setKeyOk(null));
  }, [load]);

  const estimate = async () => {
    setBusy(true);
    setError(null);
    try {
      await saveScene();
      const est = await genmedia.estimate(projectId, form);
      setLevel(est.publication.level);
      setJob(est.cost_job);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const generate = async (approved: CostJob) => {
    setBusy(true);
    try {
      await genmedia.generate(projectId, { ...form, cost_job_id: approved.id });
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("gen.title")}</h3>
      <p className="text-[11px] text-muted">{t("gen.about")}</p>
      {keyOk === false ? <Notice tone="warning">{t("gen.noKey")}</Notice> : null}
      {venue ? <Notice tone="warning">{t("error.ai_locked_by_venue")}</Notice> : null}
      <div className="grid gap-2 md:grid-cols-6">
        <Field label={t("gen.kind")}>
          <Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as GenMediaIn["kind"] })}>
            <option value="video">{t("gen.video")}</option>
            <option value="image">{t("gen.image")}</option>
          </Select>
        </Field>
        <div className="md:col-span-3">
          <Field label={t("gen.prompt")}>
            <TextInput value={form.prompt} maxLength={2000} placeholder={t("gen.promptHint")} onChange={(e) => setForm({ ...form, prompt: e.target.value })} />
          </Field>
        </div>
        {form.kind === "video" ? (
          <>
            <Field label={t("gen.seconds")}>
              <TextInput type="number" min={3} max={15} value={form.seconds} onChange={(e) => setForm({ ...form, seconds: Math.min(15, Math.max(3, Math.round(Number(e.target.value) || 3))) })} />
            </Field>
            <Field label={t("gen.resolution")}>
              <Select value={form.resolution} onChange={(e) => setForm({ ...form, resolution: e.target.value as GenMediaIn["resolution"] })}>
                {["360p", "720p", "1080p", "4k"].map((r) => <option key={r} value={r}>{r}</option>)}
              </Select>
            </Field>
          </>
        ) : (
          <Field label={t("gen.size")}>
            <Select value={form.size} onChange={(e) => setForm({ ...form, size: e.target.value as GenMediaIn["size"] })}>
              {["0.5K", "1K", "2K", "4K"].map((r) => <option key={r} value={r}>{r}</option>)}
            </Select>
          </Field>
        )}
      </div>
      <div className="flex items-center gap-2">
        <Button disabled={busy || Boolean(venue) || form.prompt.trim().length < 3} onClick={() => void estimate()}>{busy ? t("ai.working") : t("gen.make")}</Button>
        {level === "prohibited" ? <Badge tone="err">{t("gen.prohibited")}</Badge> : null}
      </div>
      {job ? <CostApprovalDialog job={job} onClose={() => setJob(null)} onApproved={(a) => { setJob(null); void generate(a); }} /> : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      <div className="grid gap-2 md:grid-cols-4">
        {items.map((m) => (
          <div key={m.id} className="flex flex-col gap-1 rounded border border-line p-1 text-[11px]">
            {m.kind === "video" ? (
              <video src={url(`/projects/${projectId}/genmedia/${m.id}/file`)} controls className="w-full rounded" />
            ) : (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={url(`/projects/${projectId}/genmedia/${m.id}/file`)} alt={m.prompt} className="w-full rounded" />
            )}
            <span className="truncate" title={m.prompt}>{m.prompt}</span>
            <span className="text-muted">{m.model} · {usd(m.cost_usd)} · {t("gen.watermark")}</span>
            <Button onClick={() => void genmedia.remove(projectId, m.id).then(load)}>{t("timeline.captionRemove")}</Button>
          </div>
        ))}
      </div>
    </section>
  );
}
