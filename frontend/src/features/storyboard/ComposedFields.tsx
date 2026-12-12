"use client";

import { useEffect, useState } from "react";
import { Badge, Field, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { withValue } from "@/features/editor/chirality/structures/composed/edit";
import type { ComposedStructure, Shot } from "@/lib/api/types";

/** 조립 구조의 값 표: 값 · 근거 · 논문 문장. */
export function StructureValues({ structure, onChange }: { structure: ComposedStructure; onChange: (next: ComposedStructure) => void }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-1">{structure.parts.map((p) => <Badge key={p.id}>{p.label || p.id}</Badge>)}</div>
      <table className="w-full text-[11px]">
        <thead>
          <tr className="text-left text-muted"><th>{t("paper.colField")}</th><th>{t("paper.colValue")}</th><th>{t("paper.colBasis")}</th><th>{t("paper.colQuote")}</th></tr>
        </thead>
        <tbody>
          {structure.values.map((v) => (
            <tr key={v.name} className="border-t border-line align-top">
              <td>{v.label || v.name}{v.unit === "nm" || v.unit === "deg" ? ` (${v.unit === "deg" ? "°" : "nm"})` : ""}</td>
              <td className="w-24"><Draft numeric value={String(v.value)} onCommit={(x) => Number.isFinite(Number(x)) && x.trim() && onChange(withValue(structure, v.name, Number(x)))} /></td>
              <td>{t(`composed.basis.${v.basis}`)}{v.page ? ` · p.${v.page}` : ""}</td>
              <td>
                {v.verified === null ? null : <Badge tone={v.verified ? "ok" : "warn"}>{v.verified ? t("paper.verified", { page: v.page ?? "?" }) : t("paper.quoteUnverified")}</Badge>}{" "}
                {v.quote ? <span className="text-muted">“{v.quote}”</span> : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 부품 장면의 칸: 나타나거나 사라질 부품, 또는 바꿔 볼 값. */
export function ShotParts({ shot, structure, onChange }: { shot: Shot; structure: ComposedStructure; onChange: (patch: Partial<Shot>) => void }) {
  const { t } = useI18n();
  const chosen = shot.parts ?? [];
  if (shot.kind === "add_parts" || shot.kind === "remove_parts" || shot.kind === "show_parts") {
    return (
      <fieldset className="col-span-2 md:col-span-6">
        <legend className="mb-1 text-[11px] text-muted">{t("story.parts")}</legend>
        <div className="flex flex-wrap gap-1">
          {structure.parts.map((p) => {
            const at = chosen.indexOf(p.id);
            return (
              <button key={p.id} type="button" aria-pressed={at >= 0} onClick={() => onChange({ parts: at >= 0 ? chosen.filter((i) => i !== p.id) : [...chosen, p.id] })}
                className={`rounded border px-2 py-1 text-[11px] ${at >= 0 ? "border-accent bg-accent/15" : "border-line hover:border-accent"}`}>
                {at >= 0 ? `${at + 1}. ` : ""}{p.label || p.id}
              </button>
            );
          })}
        </div>
      </fieldset>
    );
  }
  if (shot.kind !== "vary") return null;
  return (
    <>
      <div className="col-span-2">
        <Field label={t("story.varyName")}>
          <Select value={shot.vary_name ?? ""} onChange={(e) => onChange({ vary_name: e.target.value })}>
            <option value="">—</option>
            {structure.values.map((v) => <option key={v.name} value={v.name}>{v.label || v.name}</option>)}
          </Select>
        </Field>
      </div>
      <div className="col-span-2">
        <Field label={t("story.varyValues")}>
          <Draft value={(shot.vary_values ?? []).join(", ")} onCommit={(x) => onChange({ vary_values: x.split(/[,\s]+/).filter(Boolean).map(Number).filter(Number.isFinite).slice(0, 5) })} />
        </Field>
      </div>
    </>
  );
}

/** 칸을 벗어날 때 반영. */
function Draft({ value, onCommit, numeric }: { value: string; onCommit: (v: string) => void; numeric?: boolean }) {
  const [text, setText] = useState(value);
  useEffect(() => { setText(value); }, [value]);
  return <TextInput value={text} inputMode={numeric ? "decimal" : undefined} onChange={(e) => setText(e.target.value)} onBlur={() => text !== value && onCommit(text)}
    onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />;
}
