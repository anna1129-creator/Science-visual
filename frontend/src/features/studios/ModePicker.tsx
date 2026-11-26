"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { StudioMode } from "@/lib/api/types";
import { MODE_ACCENT, MODES } from "./modes";

/** 세 모드 중 하나 고르기(카드 세 장). compact 면 한 줄 단추. */
export function ModePicker({ value, onChange, compact = false }: { value: StudioMode | null; onChange: (mode: StudioMode) => void; compact?: boolean }) {
  const { t } = useI18n();
  return (
    <div className={compact ? "flex flex-wrap gap-1" : "grid gap-2 md:grid-cols-3"} role="radiogroup" aria-label={t("studio.pick")}>
      {MODES.map((mode) => {
        const on = value === mode;
        return (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={on}
            onClick={() => onChange(mode)}
            className={`flex flex-col gap-1 rounded border text-left ${compact ? "px-2 py-1" : "p-3"} ${on ? "bg-panel-2" : "hover:bg-panel-2"}`}
            style={{ borderColor: on ? MODE_ACCENT[mode] : undefined, borderLeftWidth: 4, borderLeftColor: MODE_ACCENT[mode] }}
          >
            <span className="text-[12px] font-semibold">{t(`studio.${mode}`)}</span>
            {compact ? null : <span className="text-[11px] text-muted">{t(`studio.${mode}About`)}</span>}
          </button>
        );
      })}
    </div>
  );
}
