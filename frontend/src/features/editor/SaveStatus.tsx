"use client";

import { Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { isDirty, useEditor } from "./state/store";

/** 저장 상태(다른 창 충돌 · 실패도 분명히). */
export function SaveStatus({ save, reload }: { save: () => Promise<boolean>; reload: () => void }) {
  const { t, tError } = useI18n();
  const state = useEditor((s) => s.saveState);
  const error = useEditor((s) => s.saveError);
  const dirty = useEditor((s) => isDirty(s));

  if (state === "conflict") {
    return (
      <span role="alert" className="flex items-center gap-2 text-[12px] text-err">
        {t("editor.conflict")}
        <Button onClick={reload}>{t("common.reload")}</Button>
      </span>
    );
  }
  if (state === "error") {
    return (
      <span role="alert" className="flex items-center gap-2 text-[12px] text-err" title={tError(error)}>
        {t("editor.saveFailed")}: {tError(error)}
        <Button onClick={() => void save()}>{t("common.retry")}</Button>
      </span>
    );
  }
  return (
    <span role="status" className={`text-[12px] ${dirty || state === "saving" ? "text-warn" : "text-muted"}`}>
      {state === "saving" ? t("editor.saving") : dirty ? t("editor.unsaved") : t("editor.saved")}
    </span>
  );
}
