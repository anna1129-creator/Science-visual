"use client";

import { useState } from "react";
import { Button, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { AiTaskButton } from "./AiTaskButton";
import type { PolicyGate } from "./policyGate";

export interface SourceCheck { path: string; value: unknown; quote: string; page: number | null; verified: boolean; verified_page: number | null; reason: string | null }
interface Result<T> {
  reply: string;
  proposed: T;
  applied: { op: string; path: string }[];
  rejected: { op: string; path: string; reason: string }[];
  sources?: SourceCheck[];
}

/**
 * 글로 만들기 칸(글 → 모식도 · 3D 장면, AI · 보낼 때마다 요금 확인): 글(· PDF) → 서버가 값 목록을 적용 · 검사(+ 출처 대조) →
 * 미리 보기 → [적용](실행 취소 가능). 제출처가 있으면 잠금(서버도 거절).
 */
export function TextToDoc<T>({ projectId, task, doc, context, locked, lockedReason, about, placeholder, withPdf, withInstruction, onPreview, onApply, gateFor }: {
  projectId: () => Promise<number>;
  task: "text_to_schematic" | "text_to_scene";
  doc: T;
  context?: Record<string, unknown>;
  locked: boolean;
  lockedReason: string;
  about: string;
  placeholder: string;
  withPdf?: boolean;
  withInstruction?: boolean;
  onPreview: (proposed: T | null) => void;
  onApply: (proposed: T) => void;
  gateFor?: (project: number) => Promise<PolicyGate | null>;
}) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const [instruction, setInstruction] = useState("");
  const [pdf, setPdf] = useState<File | null>(null);
  const [result, setResult] = useState<Result<T> | null>(null);

  const close = () => {
    setResult(null);
    onPreview(null);
  };
  if (locked) return <p className="p-3 text-[11px] text-muted">{lockedReason}</p>;
  const sources = result?.sources ?? [];
  return (
    <div className="flex flex-col gap-1.5 p-3 text-[12px]">
      <p className="text-[11px] text-muted">{about}</p>
      <textarea className="min-h-28 rounded border border-line bg-bg p-1.5 text-[12px]" value={text} maxLength={withPdf ? 30000 : 4000}
        placeholder={placeholder} aria-label={about} onKeyDown={(e) => e.stopPropagation()} onChange={(e) => setText(e.target.value)} />
      {withPdf ? (
        <label className="flex items-center gap-1 text-[11px] text-muted">
          {t("ft.orPdf")}
          <input type="file" accept="application/pdf" className="min-w-0 text-[11px]" onChange={(e) => setPdf(e.target.files?.[0] ?? null)} />
        </label>
      ) : null}
      {withInstruction ? (
        <TextInput value={instruction} maxLength={1000} placeholder={t("ft.sceneInstruction")} onKeyDown={(e) => e.stopPropagation()}
          onChange={(e) => setInstruction(e.target.value)} />
      ) : null}
      <AiTaskButton projectId={projectId} task={task} label={t("ft.make")} file={withPdf ? pdf : null} gateFor={gateFor}
        payload={{ text, instruction, doc: doc as unknown as Record<string, unknown>, context: context ?? {} }}
        disabled={!text.trim() && !(withPdf && pdf)}
        onResult={(r) => {
          const next = r as unknown as Result<T>;
          setResult(next);
          onPreview(next.applied.length ? next.proposed : null);
        }} />
      {result ? (
        <div className="flex flex-col gap-1 rounded border border-accent/50 bg-accent/10 p-2">
          <div>✦ {result.reply || t("ai.edit.noReply")}</div>
          <div className="text-[11px] text-muted">{t("ai.edit.summary", { applied: result.applied.length, rejected: result.rejected.length })}</div>
          {sources.length ? (
            <details open className="text-[11px]">
              <summary className="cursor-pointer text-muted">{t("ft.sources", { verified: sources.filter((s) => s.verified).length, total: sources.length })}</summary>
              <ul className="ml-1 flex flex-col gap-0.5">
                {sources.map((s, i) => (
                  <li key={i} title={s.quote} className={s.verified ? "" : "text-warn"}>
                    {s.verified ? "✓" : "⚠"} <span className="num">{s.path} = {JSON.stringify(s.value)}</span>
                    {s.verified ? <span className="text-muted"> · p.{s.verified_page}</span> : <span> · {t(`ft.reason.${s.reason}` as MessageKey)}</span>}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
          {result.rejected.length ? (
            <details className="text-[11px] text-muted">
              <summary className="cursor-pointer">{t("ai.edit.why")}</summary>
              <ul className="ml-4 list-disc">{result.rejected.map((r, i) => <li key={i}><span className="num">{r.op} {r.path}</span> — {r.reason}</li>)}</ul>
            </details>
          ) : null}
          <div className="flex gap-1">
            <Button variant="primary" disabled={!result.applied.length} onClick={() => {
              onApply(result.proposed);
              setResult(null);
            }}>{t("ai.edit.apply")}</Button>
            <Button variant="ghost" onClick={close}>{t("common.cancel")}</Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
