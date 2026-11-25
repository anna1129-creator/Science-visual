"use client";

import { useState } from "react";
import { Button, Field, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { ChiralSource, ChiralValue } from "@/lib/api/types";

const KINDS: ChiralSource["kind"][] = ["paper", "estimate", "user", "unstated", "preset"];

/** 값 하나의 출처 적기. 저장하면 지금 값을 '출처가 말하는 값'으로 함께 적는다. */
export function SourceEditor({
  value,
  valueText,
  source,
  onSave,
  onRemove,
  onRestore,
  onClose,
}: {
  value: ChiralValue;
  valueText: string;
  source: ChiralSource | undefined;
  onSave: (source: ChiralSource) => void;
  onRemove: () => void;
  onRestore: (() => void) | null;
  onClose: () => void;
}) {
  const { t, tCode } = useI18n();
  const [kind, setKind] = useState<ChiralSource["kind"]>(source?.kind ?? "paper");
  const [label, setLabel] = useState(source?.label ?? "");
  const [page, setPage] = useState(source?.page ? String(source.page) : "");
  const [quote, setQuote] = useState(source?.quote ?? "");
  const [note, setNote] = useState(source?.note ?? "");
  const pageNumber = page.trim() ? Number(page) : null;
  const pageBad = pageNumber !== null && !(Number.isInteger(pageNumber) && pageNumber >= 1 && pageNumber <= 100000);
  const needsLabel = (kind === "paper" || kind === "estimate" || kind === "preset") && !label.trim();

  const save = () => {
    if (pageBad || needsLabel) return;
    onSave({
      kind,
      value,
      label: label.trim() || null,
      page: pageNumber,
      quote: quote.trim() || null,
      note: note.trim() || null,
    });
  };

  return (
    <div className="flex flex-col gap-1.5 rounded border border-line bg-bg/60 p-2">
      <p className="text-[11px] text-muted">{t("chiral.source.saveNote", { value: valueText })}</p>
      {source && onRestore ? (
        <div className="flex items-center justify-between gap-2 text-[11px]">
          <span>{t("chiral.source.recorded", { value: String(source.value) })}</span>
          <Button onClick={onRestore}>{t("chiral.source.restore")}</Button>
        </div>
      ) : null}
      <Field label={t("chiral.source.kind")}>
        <Select value={kind} onChange={(e) => setKind(e.target.value as ChiralSource["kind"])}>
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {tCode("chiral.sourceKind", k)}
            </option>
          ))}
        </Select>
      </Field>
      {kind === "estimate" ? <p className="text-[11px] text-warn">{t("chiral.source.estimateNote")}</p> : null}
      <Field label={t("chiral.source.label")} hint={needsLabel ? <span className="text-err">{t("chiral.source.labelNeeded")}</span> : undefined}>
        <TextInput value={label} maxLength={300} placeholder={t("chiral.source.labelPlaceholder")} onChange={(e) => setLabel(e.target.value)} />
      </Field>
      <Field label={t("chiral.source.page")} hint={pageBad ? <span className="text-err">{t("chiral.source.pageBad")}</span> : undefined}>
        <TextInput value={page} inputMode="numeric" onChange={(e) => setPage(e.target.value)} />
      </Field>
      <Field label={t("chiral.source.quote")}>
        <textarea
          className="min-h-[56px] w-full rounded border border-line bg-bg px-1.5 py-1 text-[12px]"
          value={quote}
          maxLength={1500}
          placeholder={t("chiral.source.quotePlaceholder")}
          onChange={(e) => setQuote(e.target.value)}
        />
      </Field>
      <Field label={t("chiral.source.note")}>
        <TextInput value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <div className="flex flex-wrap justify-end gap-1">
        {source ? (
          <Button variant="danger" onClick={onRemove}>
            {t("chiral.source.remove")}
          </Button>
        ) : null}
        <Button onClick={onClose}>{t("common.cancel")}</Button>
        <Button variant="primary" onClick={save} disabled={pageBad || needsLabel}>
          {t("common.save")}
        </Button>
      </div>
    </div>
  );
}
