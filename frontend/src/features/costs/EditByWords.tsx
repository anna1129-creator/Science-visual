"use client";

import { useRef, useState } from "react";
import { Button, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { AiTaskButton } from "./AiTaskButton";
import type { PolicyGate } from "./policyGate";

export type EditTarget = "image" | "scene" | "chart";

interface Result<T> {
  reply: string;
  proposed: T;
  applied: { op: string; path: string }[];
  rejected: { op: string; path: string; reason: string }[];
}

/**
 * 말로 고치기(바이브 편집) 막대: 문장 → 요금 확인 · 승인 → AI 가 '바꿀 값 목록' → 서버가 적용 · 검사 → 미리 보기 → [적용] / [취소].
 * 그림 편집기 · 3D 영상 편집기가 같이 쓴다. 제출처가 있으면 잠금(서버도 거절).
 */
export function EditByWords<T>({ projectId, target, doc, context, locked, lockedReason, placeholder, onPreview, onApply, gateFor }: {
  projectId: () => Promise<number>;
  target: EditTarget;
  doc: T;
  context?: Record<string, unknown>;
  locked: boolean;
  lockedReason: string;
  placeholder: string;
  /** 제안을 화면에 미리 보이기(null = 미리 보기 끝). */
  onPreview: (proposed: T | null) => void;
  /** [적용]: 실행 취소할 수 있는 편집 하나로 넣기. */
  onApply: (proposed: T) => void;
  gateFor?: (project: number) => Promise<PolicyGate | null>;
}) {
  const { t } = useI18n();
  const [instruction, setInstruction] = useState("");
  const [result, setResult] = useState<Result<T> | null>(null);
  const wrap = useRef<HTMLDivElement>(null);

  const close = () => {
    setResult(null);
    onPreview(null);
  };

  return (
    <div className="border-t border-line bg-panel px-3 py-2 text-[12px]">
      {result ? (
        <div className="mb-2 flex flex-wrap items-start gap-2 rounded border border-accent/50 bg-accent/10 p-2">
          <div className="min-w-0 flex-1">
            <div>✦ {result.reply || t("ai.edit.noReply")}</div>
            <div className="text-[11px] text-muted">
              {t("ai.edit.summary", { applied: result.applied.length, rejected: result.rejected.length })}
            </div>
            {result.rejected.length ? (
              <details className="text-[11px] text-muted">
                <summary className="cursor-pointer">{t("ai.edit.why")}</summary>
                <ul className="ml-4 list-disc">
                  {result.rejected.map((r, i) => <li key={i} className="num">{r.path} — {r.reason}</li>)}
                </ul>
              </details>
            ) : null}
          </div>
          <Button variant="primary" disabled={!result.applied.length} onClick={() => {
            onApply(result.proposed);
            setResult(null);
            setInstruction("");
          }}>{t("ai.edit.apply")}</Button>
          <Button variant="ghost" onClick={close}>{t("common.cancel")}</Button>
        </div>
      ) : null}
      <div ref={wrap} className="flex items-start gap-2">
        <span className="mt-1.5 shrink-0 font-semibold text-accent">✦ {t("ai.edit.title")}</span>
        <TextInput value={instruction} maxLength={1000} disabled={locked} placeholder={locked ? lockedReason : placeholder}
          aria-label={t("ai.edit.title")}
          onChange={(e) => setInstruction(e.target.value)}
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.key === "Enter" && !e.nativeEvent.isComposing && instruction.trim()) wrap.current?.querySelector<HTMLButtonElement>("[data-send] button")?.click();
          }} />
        <span data-send className="shrink-0">
          <AiTaskButton projectId={projectId} task="edit_by_words" label={t("ai.edit.send")} gateFor={gateFor}
            payload={{ target, instruction: instruction.trim(), doc: doc as unknown as Record<string, unknown>, context: context ?? {} }}
            disabled={locked || !instruction.trim()}
            onResult={(r) => {
              const next = r as unknown as Result<T>;
              setResult(next);
              onPreview(next.applied.length ? next.proposed : null);
            }} />
        </span>
      </div>
    </div>
  );
}
