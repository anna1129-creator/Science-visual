"use client";

import { useEffect, useRef, useState } from "react";
import { Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { chiral } from "@/lib/api/endpoints";
import type { ChiralBuildPart, ComposedPart, ComposedStructure, PartFinish } from "@/lib/api/types";
import { asStructure, canRemove, isShown, shapeText, withoutPart, withPart, withShapeText, withShown } from "./edit";

const FINISHES: PartFinish[] = ["metal", "glossy", "matte", "glass"];

/** 끄는 동안에는 이 칸만 바뀌고, 손을 멈추면 한 번 반영한다(색 · 투명도를 끌 때마다 모양을 다시 받지 않게). */
function useSettled<T>(value: T, commit: (v: T) => void): [T, (v: T) => void] {
  const [draft, setDraft] = useState(value);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const latest = useRef(commit);
  useEffect(() => { latest.current = commit; });
  useEffect(() => { setDraft(value); }, [value]);
  useEffect(() => () => clearTimeout(timer.current), []);
  return [draft, (v) => {
    setDraft(v);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => latest.current(v), 250);
  }];
}

/** 부품 하나: 보이기 · 색 · 이름 · 물질 · 마감, 펼치면 모양을 만든 식까지 고친다. */
export function PartRow({ structure, part, look, onChange }: {
  structure: ComposedStructure; part: ComposedPart; look: ChiralBuildPart | undefined; onChange: (next: ComposedStructure) => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const name = part.label || part.id;
  const shown = isShown(structure, part.id);
  const set = (patch: Partial<ComposedPart>) => onChange(withPart(structure, part.id, patch));
  const [color, setColor] = useSettled(part.color ?? look?.color ?? "#9aa5b1", (v) => set({ color: v }));
  const [opacity, setOpacity] = useSettled(part.opacity, (v) => set({ opacity: v }));
  return (
    <div className="rounded border border-line">
      <div className="flex items-center gap-2 px-2 py-1">
        <input type="checkbox" checked={shown} aria-label={t("composed.show", { name })} onChange={(e) => onChange(withShown(structure, part.id, e.target.checked))} />
        <input type="color" value={color} aria-label={t("composed.color", { name })} className="h-5 w-6 cursor-pointer border-0 bg-transparent p-0"
          onChange={(e) => setColor(e.target.value)} />
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={`min-w-0 flex-1 truncate text-left text-[12px] ${shown ? "" : "text-muted"}`} title={name}>
          {name}{part.material && part.material !== name ? <span className="text-muted"> · {part.material}</span> : null}
        </button>
        <span aria-hidden className="text-muted">{open ? "▾" : "▸"}</span>
      </div>
      {open ? (
        <div className="flex flex-col gap-2 border-t border-line p-2">
          <Field label={t("composed.partName")}><Text value={part.label} onCommit={(label) => set({ label })} max={120} /></Field>
          <Field label={t("composed.material")} hint={t("composed.materialHelp")}><Text value={part.material} onCommit={(material) => set({ material })} max={60} /></Field>
          <Field label={t("composed.finish")}>
            <Select value={part.finish ?? ""} onChange={(e) => set({ finish: (e.target.value || null) as PartFinish | null })}>
              <option value="">{t("composed.finish.auto")}</option>
              {FINISHES.map((f) => <option key={f} value={f}>{t(`composed.finish.${f}`)}</option>)}
            </Select>
          </Field>
          <label className="flex items-center gap-2 text-[11px]">
            <span className="shrink-0 text-muted">{t("composed.opacity")}</span>
            <input type="range" min={0.05} max={1} step={0.05} value={opacity} className="min-w-0 flex-1" onChange={(e) => setOpacity(Number(e.target.value))} />
          </label>
          {part.quote ? <p className="text-[11px] text-muted">“{part.quote}”{part.page ? ` p.${part.page}` : ""}</p> : null}
          <ShapeEditor key={shapeText(part)} part={part} structure={structure} onApply={onChange} />
          <div className="flex flex-wrap gap-2">
            {part.color ? <Button onClick={() => set({ color: null })}>{t("composed.colorAuto")}</Button> : null}
            <Button disabled={!canRemove(structure, part.id)} onClick={() => onChange(withoutPart(structure, part.id))}>{t("composed.remove")}</Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** 칸을 벗어나거나 Enter 를 누를 때 반영하는 글 칸. */
function Text({ value, onCommit, max }: { value: string; onCommit: (v: string) => void; max: number }) {
  const [text, setText] = useState(value);
  return <TextInput value={text} maxLength={max} onChange={(e) => setText(e.target.value)} onBlur={() => text !== value && onCommit(text)}
    onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />;
}

/** 모양을 만든 식(JSON). 서버가 실제로 만들어 본 뒤에만 장면에 넣는다(틀린 식이 저장을 막지 않게). */
function ShapeEditor({ part, structure, onApply }: { part: ComposedPart; structure: ComposedStructure; onApply: (next: ComposedStructure) => void }) {
  const { t, tCode } = useI18n();
  const [text, setText] = useState(shapeText(part));
  const [bad, setBad] = useState("");
  const [busy, setBusy] = useState(false);
  const apply = async () => {
    const next = withShapeText(part, text);
    if (!next) return setBad(t("composed.shapeBad"));
    const changed = { ...structure, parts: structure.parts.map((p) => (p.id === part.id ? next : p)) };
    setBusy(true);
    setBad("");
    try {
      const built = await chiral.build(asStructure({ ...changed, show: [part.id] }));
      const failed = built.issues.find((i) => i.level === "error");
      if (failed) setBad(tCode("issue", failed.code, { ...failed.params, reason: tCode("composed.reason", String(failed.params.reason)) }));
      else onApply(changed);
    } catch {
      setBad(t("composed.shapeBad"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <details>
      <summary className="cursor-pointer text-[11px] text-muted">{t("composed.shape")}</summary>
      <p className="my-1 text-[11px] text-muted">{t("composed.shapeHelp")}</p>
      <textarea value={text} rows={10} spellCheck={false} aria-label={t("composed.shape")} onChange={(e) => setText(e.target.value)}
        className="w-full rounded border border-line bg-panel-2 p-1.5 font-mono text-[11px]" />
      {bad ? <Notice tone="error">{bad}</Notice> : null}
      <Button disabled={busy || text === shapeText(part)} onClick={() => void apply()}>{t("composed.shapeApply")}</Button>
    </details>
  );
}
