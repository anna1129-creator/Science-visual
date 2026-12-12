"use client";

import { useState } from "react";
import { Badge } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { ComposedStructure, ComposedValue } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { NumberField } from "../../../inspector/NumberField";
import { usedBy, withValue } from "./edit";

const UNIT = { nm: "nm", deg: "°", count: "", ratio: "" } as const;

/** 값 하나: 숫자 + 근거(논문에 적힘 · 그림에서 잼 · 정한 값 · 직접 정함). 누르면 논문 문장과 이 값을 쓰는 부품이 보인다. */
export function ValueRow({ structure, value, onChange }: { structure: ComposedStructure; value: ComposedValue; onChange: (next: ComposedStructure) => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const size = Math.max(Math.abs(value.value), value.unit === "count" ? 4 : 1);
  const unit = UNIT[value.unit];
  const unverified = value.basis === "stated_in_text" && value.verified === false;
  const tone = unverified ? "warn" : value.basis === "stated_in_text" ? "ok" : value.basis === "measured_from_figure" ? "info" : "muted";
  const users = open ? usedBy(structure, value) : [];
  return (
    <div className="flex flex-col gap-0.5">
      <NumberField label={`${value.label || value.name}${unit ? ` (${unit})` : ""}`} value={value.value} min={value.value < 0 ? -size * 3 : 0} max={size * 3}
        step={value.unit === "count" ? 1 : Number((size / 200).toPrecision(1))} onCommit={(v) => onChange(withValue(structure, value.name, v))} />
      <button type="button" className="flex flex-wrap items-center gap-1 self-end text-[10px] text-muted hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Badge tone={tone}>{unverified ? t("composed.basis.unverified") : t(`composed.basis.${value.basis}`)}</Badge>
        {value.page ? `p.${value.page}` : null}
      </button>
      {open ? (
        <div className="rounded border border-line px-2 py-1 text-[11px] text-muted">
          {value.quote ? <p>“{value.quote}”</p> : <p>{t("composed.noQuote")}</p>}
          {value.basis === "user" && value.quote ? <p>{t("composed.changedByYou", { value: formatNumber(value.value, 6) })}</p> : null}
          {users.length ? <p>{t("composed.usedBy", { parts: users.join(", ") })}</p> : null}
        </div>
      ) : null}
    </div>
  );
}
