"use client";

import { useState } from "react";
import { Badge, Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Approval, FeatureState, VenuePolicy } from "@/lib/api/types";
import { answersComplete, makeApproval, venueTextKey, type Answers } from "./publication";

/** AI 기능을 쓰기 전 확인 창. 규정 수준에 따라 묻는 것이 늘어난다(보수적으로). */
export function ApprovalDialog({
  state,
  entry,
  onApprove,
  onClose,
}: {
  state: FeatureState;
  entry: VenuePolicy;
  onApprove: (approval: Approval) => void;
  onClose: () => void;
}) {
  const { t, tCode } = useI18n();
  const [answers, setAnswers] = useState<Answers>({ read: false, checked_rules: false, written_permission: false, note: "" });
  const set = (patch: Partial<Answers>) => setAnswers((a) => ({ ...a, ...patch }));
  const quotes = entry.quotes.filter((q) => q.features.includes(state.feature));
  const ok = answersComplete(state, answers);
  const whereKey = venueTextKey("venueWhere", state.venue);
  const where = whereKey ? tCode(whereKey.prefix, whereKey.code) : entry.disclosure;
  const box = (checked: boolean, onChange: (v: boolean) => void, label: string) => (
    <label className="flex items-start gap-2">
      <input type="checkbox" className="mt-0.5" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );

  return (
    <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div className="flex max-h-full w-full max-w-lg flex-col gap-2 overflow-auto rounded border border-line bg-panel p-4 text-[12px]" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-[14px] font-semibold">{t("publication.askTitle", { feature: tCode("publication.feature", state.feature) })}</h2>
        <p className="text-muted">{tCode("publication.featureHelp", state.feature)}</p>
        <div className="flex flex-wrap items-center gap-1">
          <span>{state.venue ? entry.name : t("publication.undecided")}</span>
          <Badge tone={state.level === "prohibited" ? "err" : state.level === "allowed" || state.level === "disclosure" ? "ok" : "warn"}>
            {tCode("publication.level", state.level)}
          </Badge>
          <Badge tone={entry.verification === "official" ? "ok" : "warn"}>{tCode("publication.verification", entry.verification)}</Badge>
        </div>
        {state.level === "prohibited" ? <Notice tone="error">{t("publication.prohibitedWarning")}</Notice> : null}
        {state.level === "unknown" || state.level === "permission" ? <Notice tone="warning">{tCode("publication.levelAsk", state.level)}</Notice> : null}
        {state.venue === null ? <Notice tone="info">{t("publication.undecidedAsk")}</Notice> : null}
        {quotes.length ? (
          <div className="flex flex-col gap-1">
            <span className="font-medium">{t("publication.quotes")}</span>
            {quotes.map((q, i) => (
              <blockquote key={i} className="border-l-2 border-line pl-2 text-muted">
                “{q.text}”{" "}
                <a className="text-accent underline" href={q.url} target="_blank" rel="noreferrer">
                  {q.status === "official" ? t("publication.sourceOfficial") : t("publication.sourceSecondary")}
                </a>
              </blockquote>
            ))}
          </div>
        ) : null}
        {where ? (
          <p className="text-muted">
            {t("publication.where")}: {where}
          </p>
        ) : null}
        <div className="flex flex-col gap-1.5 rounded border border-line p-2">
          {box(answers.read, (read) => set({ read }), t("publication.answerRead"))}
          {state.requires === "checked_rules" ? box(answers.checked_rules, (checked_rules) => set({ checked_rules }), t("publication.answerChecked")) : null}
          {state.requires === "written_permission"
            ? box(answers.written_permission, (written_permission) => set({ written_permission }), t("publication.answerWritten"))
            : null}
          <label className="flex flex-col gap-0.5">
            <span>
              {t("publication.note")}
              {state.requires === "written_permission" ? ` (${t("publication.required")})` : ""}
            </span>
            <textarea
              className="min-h-[48px] w-full rounded border border-line bg-bg px-1.5 py-1 text-[12px]"
              maxLength={1000}
              placeholder={t("publication.notePlaceholder")}
              value={answers.note}
              onChange={(e) => set({ note: e.target.value })}
            />
          </label>
        </div>
        <p className="text-[11px] text-muted">{t("publication.recordNote")}</p>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button variant={state.level === "prohibited" ? "danger" : "primary"} disabled={!ok} onClick={() => onApprove(makeApproval(state, answers))}>
            {t("publication.approve")}
          </Button>
        </div>
      </div>
    </div>
  );
}
