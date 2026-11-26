"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Field, Notice, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { costs } from "@/lib/api/endpoints";
import type { CostJob, CostSettings, CostSummary, GpuRate } from "@/lib/api/types";
import { usd } from "./CostApprovalDialog";

type Approval = Awaited<ReturnType<typeof costs.approvals>>[number];

/** 비용 대시보드: 누적(전체 · 이번 달) · 남은 예산 · GPU 시간 · 서비스별 · 최근 작업 예상 대비 실제 · 설정 · 승인 기록. */
export function CostsPage() {
  const { t, tError } = useI18n();
  const [summary, setSummary] = useState<CostSummary | null>(null);
  const [settings, setSettings] = useState<CostSettings | null>(null);
  const [draft, setDraft] = useState<CostSettings | null>(null);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  const load = useCallback(async () => {
    const [s, c, a] = await Promise.all([costs.summary(), costs.settings(), costs.approvals()]);
    setSummary(s);
    setSettings(c.settings);
    setDraft(structuredClone(c.settings));
    setApprovals(a);
  }, []);
  useEffect(() => {
    load().catch(setError);
  }, [load]);

  const save = async () => {
    if (!draft) return;
    setError(null);
    setSaved(false);
    try {
      await costs.saveSettings(draft);
      setSaved(true);
      await load();
    } catch (e) {
      setError(e);
    }
  };
  const setRate = (i: number, patch: Partial<GpuRate>) => setDraft((d) => (d ? { ...d, gpu_rates: d.gpu_rates.map((r, k) => (k === i ? { ...r, ...patch } : r)) } : d));
  const num = (v: string) => (v.trim() === "" ? null : Number(v));

  const card = (label: string, value: string, tone?: "warn") => (
    <div className={`rounded border p-2 ${tone === "warn" ? "border-warn" : "border-line"}`}>
      <div className="text-[11px] text-muted">{label}</div>
      <div className="num text-[16px] font-semibold">{value}</div>
    </div>
  );

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 p-4 text-[12px]">
      <div>
        <h1 className="text-[18px] font-semibold">{t("cost.page")}</h1>
        <p className="text-muted">{t("cost.pageAbout")}</p>
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}

      {summary ? (
        <section className="grid grid-cols-2 gap-2 md:grid-cols-5">
          {card(t("cost.card.total"), usd(summary.total))}
          {card(t("cost.card.month"), usd(summary.month))}
          {card(t("cost.card.remaining"), usd(summary.month_remaining), summary.month_remaining < 0 ? "warn" : undefined)}
          {card(t("cost.card.reserved"), usd(summary.reserved))}
          {card(t("cost.card.gpuHours"), `${summary.gpu_hours.toFixed(2)} h`)}
          {card(t("cost.card.llm"), usd(summary.llm_total))}
          {card(t("cost.card.gpu"), usd(summary.gpu_total))}
          {card(t("cost.card.ai"), usd(summary.ai_api_total))}
          {card(t("cost.card.unconfirmed"), usd(summary.unconfirmed))}
          {card(t("cost.card.limits"), `${usd(summary.job_limit)} / ${usd(summary.monthly_limit)}`)}
        </section>
      ) : null}

      {summary ? (
        <section className="flex flex-col gap-1 rounded border border-line p-3">
          <h2 className="font-semibold">{t("cost.byService")}</h2>
          <div className="grid grid-cols-2 gap-x-4 md:grid-cols-4">
            {Object.entries(summary.by_service).map(([service, value]) => (
              <div key={service} className="flex justify-between">
                <span className="text-muted">{t(`cost.service.${service}` as never)}</span>
                <span className="num">{usd(value)} <span className="text-muted">({t("cost.thisMonth")} {usd(summary.by_service_month[service as keyof typeof summary.by_service_month])})</span></span>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {summary ? (
        <section className="flex flex-col gap-1 rounded border border-line p-3">
          <h2 className="font-semibold">{t("cost.recent")}</h2>
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-left text-muted">
                <th>#</th><th>{t("cost.job")}</th><th>{t("cost.status")}</th><th>{t("cost.estimate")}</th><th>{t("cost.approved")}</th>
                <th>{t("cost.actual")}</th><th>{t("cost.diff")}</th><th>{t("cost.detail")}</th>
              </tr>
            </thead>
            <tbody>
              {summary.recent.map((j) => <JobRow key={j.id} job={j} onChange={() => void load()} />)}
            </tbody>
          </table>
        </section>
      ) : null}

      {draft && settings ? (
        <section className="flex flex-col gap-2 rounded border border-line p-3">
          <h2 className="font-semibold">{t("cost.settings")}</h2>
          <div className="grid gap-2 md:grid-cols-4">
            <Field label={t("cost.set.jobLimit")}>
              <TextInput type="number" min={0} step={1} value={draft.job_limit_usd} onChange={(e) => setDraft({ ...draft, job_limit_usd: Number(e.target.value) })} />
            </Field>
            <Field label={t("cost.set.monthlyLimit")}>
              <TextInput type="number" min={0} step={1} value={draft.monthly_limit_usd} onChange={(e) => setDraft({ ...draft, monthly_limit_usd: Number(e.target.value) })} />
            </Field>
            <Field label={t("cost.set.llmBudget")}>
              <TextInput type="number" min={0} step={1} value={draft.llm_monthly_budget_usd ?? ""} onChange={(e) => setDraft({ ...draft, llm_monthly_budget_usd: num(e.target.value) })} />
            </Field>
            <Field label={t("cost.set.gpuBudget")}>
              <TextInput type="number" min={0} step={1} value={draft.gpu_monthly_budget_usd ?? ""} onChange={(e) => setDraft({ ...draft, gpu_monthly_budget_usd: num(e.target.value) })} />
            </Field>
            <Field label={t("cost.set.margin")}>
              <TextInput type="number" min={0} max={2} step={0.05} value={draft.estimate_margin} onChange={(e) => setDraft({ ...draft, estimate_margin: Number(e.target.value) })} />
            </Field>
            <Field label={t("cost.set.timezone")}>
              <TextInput value={draft.timezone} onChange={(e) => setDraft({ ...draft, timezone: e.target.value })} />
            </Field>
            <div className="flex items-end">
              <Toggle label={t("cost.set.autoShutdown")} checked={draft.gpu_auto_shutdown} onChange={(gpu_auto_shutdown) => setDraft({ ...draft, gpu_auto_shutdown })} />
            </div>
          </div>
          <p className="text-[11px] text-muted">{t("cost.set.fixed")}</p>
          <h3 className="font-medium">{t("cost.set.gpuRates")}</h3>
          {draft.gpu_rates.map((r, i) => (
            <div key={i} className="grid grid-cols-2 gap-2 md:grid-cols-5">
              <TextInput placeholder={t("cost.set.gpuName")} value={r.name} onChange={(e) => setRate(i, { name: e.target.value })} />
              <TextInput type="number" min={0} step={0.01} placeholder="$/h" value={r.usd_per_hour} onChange={(e) => setRate(i, { usd_per_hour: Number(e.target.value) })} />
              <TextInput type="number" min={0} step={1} placeholder={t("cost.set.spf")} value={r.seconds_per_frame ?? ""} onChange={(e) => setRate(i, { seconds_per_frame: num(e.target.value) })} />
              <TextInput placeholder={t("cost.set.rateSource")} value={r.source ?? ""} onChange={(e) => setRate(i, { source: e.target.value })} />
              <Button onClick={() => setDraft({ ...draft, gpu_rates: draft.gpu_rates.filter((_, k) => k !== i) })}>{t("timeline.captionRemove")}</Button>
            </div>
          ))}
          <div>
            <Button onClick={() => setDraft({ ...draft, gpu_rates: [...draft.gpu_rates, { name: "", usd_per_hour: 0, seconds_per_frame: null, source: "" }] })}>{t("cost.set.addGpu")}</Button>
          </div>
          <p className="text-[11px] text-muted">{t("cost.set.gpuHelp")}</p>
          <div className="flex items-center gap-2">
            <Button variant="primary" onClick={() => void save()}>{t("cost.set.save")}</Button>
            {saved ? <Badge tone="ok">{t("cost.set.saved")}</Badge> : null}
          </div>
        </section>
      ) : null}

      <section className="flex flex-col gap-1 rounded border border-line p-3">
        <h2 className="font-semibold">{t("cost.approvals")}</h2>
        <table className="w-full text-[11px]">
          <thead>
            <tr className="text-left text-muted"><th>{t("cost.when")}</th><th>#</th><th>{t("cost.decision")}</th><th>{t("cost.estimate")}</th><th>{t("cost.overAmount")}</th><th>{t("cost.monthAtDecision")}</th></tr>
          </thead>
          <tbody>
            {approvals.map((a) => (
              <tr key={a.id} className="border-t border-line">
                <td>{new Date(a.decided_at).toLocaleString()}</td><td>{a.job_id}</td>
                <td>{a.decision === "approved" ? (a.approval_type === "over_budget" ? t("cost.decided.over") : t("cost.decided.normal")) : t("cost.decided.rejected")}</td>
                <td>{usd(a.estimated_total_cost)}</td><td>{a.over_budget_amount ? usd(a.over_budget_amount) : "—"}</td><td>{usd(a.spent_month_at_decision)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function JobRow({ job, onChange }: { job: CostJob; onChange: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [entries, setEntries] = useState<Awaited<ReturnType<typeof costs.entries>>>([]);
  const isGpu = Boolean(job.gpu_type);
  return (
    <>
      <tr className="border-t border-line align-top">
        <td>{job.id}</td>
        <td>{job.title}{job.approval_type === "over_budget" ? <> <Badge tone="warn">{t("cost.decided.over")}</Badge></> : null}</td>
        <td>{t(`cost.jobStatus.${job.job_status}`)}</td>
        <td>{usd(job.estimated_total_cost)}</td>
        <td>{usd(job.approved_total_cost)}</td>
        <td>{usd(job.actual_total_cost)}</td>
        <td>{job.difference === null ? "—" : `${job.difference > 0 ? "+" : ""}${usd(job.difference)}`}</td>
        <td><Button onClick={() => { setOpen(!open); if (!open) costs.entries(job.id).then(setEntries, () => undefined); }}>{open ? "−" : "+"}</Button></td>
      </tr>
      {open ? (
        <tr>
          <td colSpan={8} className="pb-2">
            <div className="flex flex-col gap-1 rounded bg-black/10 p-2">
              {job.llm_model ? <div>{job.api_provider}/{job.llm_model} · {t("cost.tokens", { input: `${job.actual_input_tokens} / ${job.estimated_input_tokens}`, output: `${job.actual_output_tokens} / ${job.estimated_output_tokens}` })}</div> : null}
              {isGpu ? <div>{job.gpu_type} · {(job.gpu_runtime_seconds / 3600).toFixed(2)} h · {job.gpu_stopped_at ? t("cost.gpuStoppedAt", { at: new Date(job.gpu_stopped_at).toLocaleString() }) : t("cost.gpuNotStopped")}</div> : null}
              {entries.map((e) => (
                <div key={e.id} className="flex items-center gap-2">
                  <span>{t(`cost.service.${e.service}`)} · {usd(e.amount_usd)} · {e.confirmed ? t("cost.confirmed") : t("cost.unconfirmed")}{e.attempt > 1 ? ` · ${t("cost.attempt", { n: e.attempt })}` : ""} · {e.note}</span>
                  {!e.confirmed ? (
                    <Button onClick={() => {
                      const value = window.prompt(t("cost.confirmPrompt"), String(e.amount_usd));
                      if (value !== null && Number(value) >= 0) costs.confirmEntry(e.id, Number(value), "provider invoice").then(onChange, () => undefined);
                    }}>{t("cost.confirm")}</Button>
                  ) : null}
                </div>
              ))}
              {isGpu && !job.gpu_stopped_at ? (
                <div><Button onClick={() => costs.gpuStopped(job.id, "confirmed by user").then(onChange, () => undefined)}>{t("cost.gpuStopped")}</Button></div>
              ) : null}
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}
