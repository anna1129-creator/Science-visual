"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Field, Notice, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { ApiError } from "@/lib/api/client";
import { papers } from "@/lib/api/endpoints";
import type { ChiralSource, ChiralStructure, PaperEstimate, PaperResult, PaperStatus, PaperValue } from "@/lib/api/types";
import { CostApprovalDialog } from "@/features/costs/CostApprovalDialog";
import type { PolicyGate } from "@/features/costs/policyGate";
import { ApprovalDialog } from "../../publication/ApprovalDialog";
import { usePublicationCheck, withApproval } from "../../publication/publication";
import { saveScene } from "../../state/useAutosave";
import { useEditor } from "../../state/store";

type Stage = "idle" | "estimating" | "estimated" | "sending" | "done";

/**
 * 논문 PDF 를 Claude 에 보내 구조 값을 찾는다. 순서: 파일 고르기 → 견적(쪽 · 토큰 · 최대 요금) → 보내기(제출처 규정 확인) → 제안 표.
 * 제안은 사람이 눌러야 적용되고, 출처(쪽 · 인용 · 확인 여부)가 그 칸에 남는다.
 */
export function PaperReader({ structure, onApply }: { structure: ChiralStructure; onApply: (name: string, value: number, source: ChiralSource) => void }) {
  const { t, tCode, tError } = useI18n();
  const projectId = useEditor((s) => s.projectId);
  const publication = useEditor((s) => s.scene.publication);
  const edit = useEditor((s) => s.edit);
  const { check: policy } = usePublicationCheck(publication);
  const feature = policy?.features.find((f) => f.feature === "ai_text_assist") ?? null;
  const [status, setStatus] = useState<PaperStatus | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [focus, setFocus] = useState("");
  const [stage, setStage] = useState<Stage>("idle");
  const [estimate, setEstimate] = useState<PaperEstimate | null>(null);
  const [result, setResult] = useState<PaperResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [asking, setAsking] = useState(false);
  const [costAsk, setCostAsk] = useState(false);
  const gate: PolicyGate | null =
    feature && policy && feature.state !== "confirmed"
      ? {
          state: feature,
          entry: policy.entry,
          record: async (approval) => {
            edit((s) => ({ ...s, publication: withApproval(s.publication, approval) }));
            if (!(await saveScene())) throw useEditor.getState().saveError;
          },
        }
      : null;

  useEffect(() => {
    papers.status().then(setStatus, () => setStatus(null));
  }, []);

  if (!projectId) return null;
  const busy = stage === "estimating" || stage === "sending";

  const runEstimate = async () => {
    if (!file) return;
    setStage("estimating");
    setError(null);
    try {
      setEstimate(await papers.estimate(projectId, file, focus));
      setStage("estimated");
    } catch (e) {
      setError(e);
      setStage("idle");
    }
  };

  const send = async (approvedJobId?: number) => {
    if (!file || !estimate) return;
    const job = approvedJobId ?? (estimate.cost_job.job_status === "approved" ? estimate.cost_job.id : null);
    if (job !== null && feature && feature.state !== "confirmed") {
      setAsking(true); // 비용은 이미 승인했고 규정 확인만 남은 드문 경우
      return;
    }
    if (job === null) {
      setCostAsk(true); // 비용 승인 창(지금까지 쓴 돈과 함께) — 승인해야 보냄
      return;
    }
    setStage("sending");
    setError(null);
    try {
      if (!(await saveScene())) throw useEditor.getState().saveError;
      setResult(await papers.extract(projectId, file, focus, job));
      setStage("done");
    } catch (e) {
      if (e instanceof ApiError && e.code === "publication_not_confirmed") setAsking(true);
      setError(e);
      setStage("estimated");
    }
  };

  const apply = (v: PaperValue) => {
    if (v.value === null) return;
    const source: ChiralSource = {
      kind: v.basis === "measured_from_figure" ? "estimate" : "paper",
      value: v.value,
      label: file?.name ?? null,
      page: v.verified_page ?? v.page,
      quote: v.quote || null,
      note: [t("paper.sourceNote"), v.figure, v.verified ? null : t("paper.quoteUnverified"), v.note].filter(Boolean).join(" · ").slice(0, 500),
    };
    onApply(v.field, v.value, source);
  };

  return (
    <details className="rounded border border-line p-2">
      <summary className="cursor-pointer text-[12px] font-medium">{t("paper.title")}</summary>
      <div className="mt-2 flex flex-col gap-2 text-[12px]">
        <p className="text-[11px] text-muted">{t("paper.about")}</p>
        {status && !status.key_configured ? <Notice tone="warning">{t("paper.noKey")}</Notice> : null}
        <Field label={t("paper.file")}>
          <input
            type="file"
            accept="application/pdf"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setEstimate(null);
              setResult(null);
              setStage("idle");
            }}
          />
        </Field>
        <Field label={t("paper.focus")} hint={t("paper.focusHint")}>
          <TextInput value={focus} maxLength={500} onChange={(e) => setFocus(e.target.value)} />
        </Field>
        <div className="flex flex-wrap gap-2">
          <Button disabled={!file || busy || (status !== null && !status.key_configured)} onClick={() => void runEstimate()}>
            {stage === "estimating" ? t("paper.estimating") : t("paper.estimate")}
          </Button>
          <Button variant="primary" disabled={!estimate || busy} onClick={() => void send()}>
            {stage === "sending" ? t("paper.sending") : t("paper.send")}
          </Button>
        </div>
        {estimate ? (
          <Notice tone="info">
            {t("paper.estimateText", {
              model: estimate.model,
              pages: estimate.pages,
              tokens: estimate.input_tokens.toLocaleString(),
              cost: estimate.max_cost_usd === null ? "?" : estimate.max_cost_usd.toFixed(2),
            })}
          </Notice>
        ) : null}
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        {costAsk && estimate ? (
          <CostApprovalDialog
            gate={gate}
            job={estimate.cost_job}
            onClose={() => setCostAsk(false)}
            onReduce={() => setError(new Error(t("cost.reducePaper")))}
            onApproved={(job) => {
              setCostAsk(false);
              setEstimate({ ...estimate, cost_job: job });
              void send(job.id);
            }}
          />
        ) : null}
        {asking && feature && policy ? (
          <ApprovalDialog
            state={feature}
            entry={policy.entry}
            onClose={() => setAsking(false)}
            onApprove={(approval) => {
              edit((s) => ({ ...s, publication: withApproval(s.publication, approval) }));
              setAsking(false);
            }}
          />
        ) : null}
        {result ? (
          <div className="flex flex-col gap-2">
            <p className="text-[11px] text-muted">
              {t("paper.used", { model: result.model, input: result.usage.input_tokens, output: result.usage.output_tokens, cost: result.usage.cost_usd ?? "?" })}
            </p>
            <table className="w-full text-[11px]">
              <thead>
                <tr className="text-left text-muted">
                  <th>{t("paper.colField")}</th>
                  <th>{t("paper.colValue")}</th>
                  <th>{t("paper.colBasis")}</th>
                  <th>{t("paper.colQuote")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {result.values.map((v, i) => {
                  const applicable = v.value !== null && v.field in structure && v.basis !== "not_reported";
                  return (
                    <tr key={i} className="border-t border-line align-top">
                      <td>{v.field === "other" ? v.note : tCode("chiral.field", v.field)}</td>
                      <td className="num">{v.value === null ? "—" : `${v.value} ${v.unit}`}</td>
                      <td>
                        {t(`paper.basis.${v.basis}`)}
                        {v.figure ? ` (${v.figure})` : ""}
                      </td>
                      <td>
                        {v.quote ? (
                          <>
                            <Badge tone={v.verified ? "ok" : "warn"}>
                              {v.verified ? t("paper.verified", { page: v.verified_page ?? "?" }) : t("paper.quoteUnverified")}
                            </Badge>{" "}
                            <span className="text-muted">“{v.quote}”</span>
                          </>
                        ) : null}
                      </td>
                      <td>{applicable ? <Button onClick={() => apply(v)}>{v.verified ? t("paper.apply") : t("paper.applyAnyway")}</Button> : null}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {result.steps.length ? (
              <div>
                <div className="font-medium">{t("paper.steps")}</div>
                <ol className="list-decimal pl-5 text-[11px]">
                  {result.steps.map((s) => (
                    <li key={s.order}>
                      {s.name}
                      {s.conditions ? ` — ${s.conditions}` : ""}{" "}
                      <Badge tone={s.verified ? "ok" : "warn"}>{s.verified ? t("paper.verified", { page: s.verified_page ?? "?" }) : t("paper.quoteUnverified")}</Badge>
                    </li>
                  ))}
                </ol>
              </div>
            ) : null}
            <Notice tone="info">{t("paper.reviewNote")}</Notice>
          </div>
        ) : null}
      </div>
    </details>
  );
}
