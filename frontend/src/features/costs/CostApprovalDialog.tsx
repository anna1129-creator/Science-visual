"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { costs } from "@/lib/api/endpoints";
import type { CostJob, CostSnapshot } from "@/lib/api/types";
import { answersComplete, makeApproval, type Answers } from "@/features/editor/publication/publication";
import type { PolicyGate } from "./policyGate";

export const usd = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `$${v.toFixed(v !== 0 && Math.abs(v) < 0.1 ? 4 : 2)}`);

/**
 * 유료 작업 승인 창. 열 때마다 지금까지 쓴 돈(전체 · 이번 달 · 예약)을 함께 보여 준다.
 * 한도를 넘으면 일반 승인과 다른 '이번 작업만 한도 초과 승인'(확인 표시 필요) · 비용 줄이기 · 취소 세 가지를 준다.
 * 승인 판단은 서버가 다시 한다(사양 해시 · 예약 · 한도) — 이 창의 버튼만으로는 우회할 수 없다.
 */
export function CostApprovalDialog({ job, onApproved, onReduce, onClose, gate }: {
  job: CostJob;
  onApproved: (job: CostJob) => void;
  onReduce?: () => void;
  onClose: () => void;
  /** 아직 확인하지 않은 제출처 규정이 있으면 같은 창에서 함께 받는다(창을 두 번 띄우지 않게). */
  gate?: PolicyGate | null;
}) {
  const { t, tCode, tError } = useI18n();
  const [answers, setAnswers] = useState<Answers>({ read: false, checked_rules: false, written_permission: false, note: "" });
  const setAnswer = (patch: Partial<Answers>) => setAnswers((a) => ({ ...a, ...patch }));
  const policyOk = !gate || answersComplete(gate.state, answers);
  const [snap, setSnap] = useState<CostSnapshot | null>(null);
  const [fresh, setFresh] = useState<CostJob>(job);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    costs.snapshot().then(setSnap, setError);
    costs.job(job.id).then(setFresh, () => undefined);
  }, [job.id]);

  const checks = fresh.checks ?? job.checks;
  const over = Boolean(checks?.reasons.length);
  const llm = fresh.items.find((i) => i.service === "llm_api");
  const gpu = fresh.items.find((i) => i.service === "blender_gpu" || i.service === "cloud_gpu_instance");

  const decide = async (approve: boolean) => {
    setBusy(true);
    setError(null);
    try {
      if (approve) {
        if (gate) await gate.record(makeApproval(gate.state, answers));
        onApproved(await costs.approve(fresh.id, fresh.spec_hash, over && ack));
      }
      else {
        await costs.reject(fresh.id);
        onClose();
      }
    } catch (e) {
      setError(e);
      costs.job(job.id).then(setFresh, () => undefined);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div role="dialog" aria-modal="true" className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div className="flex max-h-full w-full max-w-lg flex-col gap-2 overflow-auto rounded border border-line bg-panel p-4 text-[12px]" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-[14px] font-semibold">{over ? t("cost.titleOver") : t("cost.title")}</h2>
        <div className="rounded border border-line p-2">
          <div className="font-medium">{t("cost.spentSoFar")}</div>
          <div className="num text-[13px]">
            {t("cost.snapshot", { total: usd(snap?.total), month: usd(snap?.month), limit: usd(snap?.monthly_limit), reserved: usd(snap?.reserved) })}
          </div>
        </div>
        <table className="w-full text-[11px]">
          <tbody>
            <tr><td className="text-muted">{t("cost.job")}</td><td>{fresh.title}</td></tr>
            {llm ? (
              <tr>
                <td className="text-muted">{t("cost.llm")}</td>
                <td>
                  {llm.provider}/{llm.model} · {t("cost.tokens", { input: (llm.input_tokens ?? 0).toLocaleString(), output: (llm.output_tokens ?? 0).toLocaleString() })}
                  {llm.output_is_upper_bound ? ` (${t("cost.upperBound")})` : ""} · {t("cost.unit", { input: llm.unit_input ?? "?", output: llm.unit_output ?? "?" })} · {usd(llm.usd)}
                </td>
              </tr>
            ) : null}
            {gpu ? (
              <tr>
                <td className="text-muted">{t("cost.gpu")}</td>
                <td>
                  {gpu.gpu_type} · {t("cost.hours", { hours: (gpu.hours ?? 0).toFixed(2), start: gpu.startup_minutes ?? 0 })} · ${gpu.usd_per_hour}/h · {usd(gpu.usd)}
                </td>
              </tr>
            ) : null}
            {fresh.items.filter((i) => i !== llm && i !== gpu).map((i, k) => (
              <tr key={k}><td className="text-muted">{t(`cost.service.${i.service}`)}</td><td>{usd(i.usd)}</td></tr>
            ))}
            <tr><td className="text-muted">{t("cost.margin")}</td><td>{fresh.items.some((i) => (i.margin ?? 0) > 0) ? t("cost.marginOn", { pct: Math.round((fresh.items.find((i) => (i.margin ?? 0) > 0)?.margin ?? 0) * 100) }) : t("cost.marginOff")}</td></tr>
            {fresh.estimated_minutes ? <tr><td className="text-muted">{t("cost.minutes")}</td><td>{t("cost.minutesValue", { minutes: Math.round(fresh.estimated_minutes) })}</td></tr> : null}
            <tr className="font-semibold"><td>{t("cost.estimate")}</td><td>{usd(fresh.estimated_total_cost)}</td></tr>
            <tr><td className="text-muted">{t("cost.monthAfter")}</td><td>{usd(checks?.month_after)} / {usd(checks?.monthly_limit)}</td></tr>
            <tr><td className="text-muted">{t("cost.totalAfter")}</td><td>{usd(checks?.total_after)}</td></tr>
            <tr><td className="text-muted">{t("cost.source")}</td><td className="text-[10px]">{Array.from(new Set(fresh.items.map((i) => i.price_source))).join(" · ")}</td></tr>
          </tbody>
        </table>
        {over && checks ? (
          <Notice tone="warning">
            <div className="font-semibold">{t("cost.overTitle", { amount: usd(checks.over_budget_amount) })}</div>
            <ul className="list-disc pl-4">
              {checks.reasons.map((r) => (
                <li key={r.code}>{t(`cost.reason.${r.code}`, { limit: usd(r.limit), over: usd(r.over) })}</li>
              ))}
            </ul>
            <label className="mt-1 flex items-center gap-1">
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              {t("cost.ack")}
            </label>
          </Notice>
        ) : null}
        {gate ? (
          <div className="flex flex-col gap-1.5 rounded border border-line p-2">
            <div className="font-medium">
              {t("cost.policyTitle", { feature: tCode("publication.feature", gate.state.feature) })} ·{" "}
              {gate.state.venue ? gate.entry.name : t("publication.undecided")} · {tCode("publication.level", gate.state.level)}
            </div>
            {gate.state.level === "prohibited" ? <Notice tone="error">{t("publication.prohibitedWarning")}</Notice> : null}
            <label className="flex items-start gap-2">
              <input type="checkbox" className="mt-0.5" checked={answers.read} onChange={(e) => setAnswer({ read: e.target.checked })} />
              <span>{t("publication.answerRead")}</span>
            </label>
            {gate.state.requires !== "read" ? (
              <label className="flex items-start gap-2">
                <input type="checkbox" className="mt-0.5" checked={answers.checked_rules || answers.written_permission}
                  onChange={(e) => setAnswer(gate.state.requires === "written_permission" ? { written_permission: e.target.checked } : { checked_rules: e.target.checked })} />
                <span>{gate.state.requires === "written_permission" ? t("publication.answerWritten") : t("publication.answerChecked")}</span>
              </label>
            ) : null}
            {gate.state.requires === "written_permission" ? (
              <textarea className="min-h-[40px] w-full rounded border border-line bg-bg px-1.5 py-1 text-[12px]" maxLength={1000}
                placeholder={t("publication.notePlaceholder")} value={answers.note} onChange={(e) => setAnswer({ note: e.target.value })} />
            ) : null}
            <p className="text-[11px] text-muted">{t("cost.policyNote")}</p>
          </div>
        ) : null}
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button disabled={busy} onClick={() => void decide(false)}>{t("cost.cancelJob")}</Button>
          {over && onReduce ? <Button disabled={busy} onClick={() => { onReduce(); onClose(); }}>{t("cost.reduce")}</Button> : null}
          <Button variant="primary" disabled={busy || (over && !ack) || !policyOk} onClick={() => void decide(true)}>
            {over ? t("cost.approveOver") : t("cost.approve")}
          </Button>
        </div>
        {over ? <p className="text-[11px] text-muted">{t("cost.overNote")}</p> : null}
        <Badge tone="muted">{t("cost.serverChecks")}</Badge>
      </div>
    </div>
  );
}
