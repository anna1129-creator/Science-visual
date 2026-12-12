"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { PaperReadSummary } from "@/lib/api/types";

/** 논문에서 읽었지만 만들 수 없어서 그림에 빠진 값 · 부품. 그림이 논문과 다를 수 있으니 그림 옆에 알린다. */
export function LeftOut({ notes }: { notes: PaperReadSummary["structure_notes"] }) {
  const { t, tCode } = useI18n();
  if (!notes?.length) return null;
  /** "이유 코드: 자세한 글" 이면 이유를 번역한다. */
  const plain = (problem: string) => {
    const found = /^([a-z_]+): (.*)$/.exec(problem);
    return found ? `${tCode("composed.reason", found[1])} (${found[2]})` : problem;
  };
  return (
    <details className="text-[11px] text-warn">
      <summary className="cursor-pointer">{t("pf.leftOut", { n: notes.length })}</summary>
      <ul className="mt-1 flex list-disc flex-col gap-1 pl-4">
        {notes.map((note, i) => <li key={i}>{tCode("issue", note.code, { name: note.name, problem: plain(note.problem) })}</li>)}
      </ul>
    </details>
  );
}
