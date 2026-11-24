"use client";

import { Badge } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Change } from "../state/history";

const TONE = { computation: "warn", structure: "info", visual: "accent", view: "muted", camera: "muted" } as const;

function short(value: unknown): string {
  if (value === undefined) return "—";
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text.length > 60 ? `${text.slice(0, 57)}…` : text;
}

/** 두 상태의 차이 목록. 계산 설정 변경과 화면 변경을 색 · 글자로 나눠 보인다. */
export function ChangeList({ changes }: { changes: Change[] }) {
  const { t } = useI18n();
  if (changes.length === 0) return <p className="text-[11px] text-muted">{t("history.same")}</p>;
  return (
    <ul className="flex max-h-60 flex-col gap-1 overflow-auto text-[11px]">
      {changes.map((c, i) => (
        <li key={i} className="flex flex-col rounded border border-line px-2 py-1">
          <div className="flex items-center gap-1">
            <Badge tone={TONE[c.category]}>{t(`history.category.${c.category}` as MessageKey)}</Badge>
            <span className="truncate font-medium">{c.name ?? t(`history.target.${c.target}` as MessageKey)}</span>
            <span className="text-muted">{t(`history.kind.${c.kind}` as MessageKey)}</span>
          </div>
          {c.path ? (
            <div className="num truncate text-muted">
              {c.path}: {short(c.before)} → {short(c.after)}
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
