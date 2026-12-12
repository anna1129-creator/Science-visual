"use client";

import type { ReactNode } from "react";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Align } from "./geometry";
import { colorName } from "./naming";
import { SHAPES, type ShapePreset } from "./pathData";
import { Popup } from "./Popup";
import { SelectSame } from "./SelectSame";
import type { Tool } from "./Stage";
import { baseColor, isShaded } from "./shade";
import { styleValue, TOOL_KIND, visibleKeys, type Style, type StyleKey } from "./style";
import type { FontKey, Layer } from "./types";

/** 논문 글자에 자주 쓰는 기호(유니코드라 PDF · SVG 에서도 글자로 남음). */
const SYMBOLS = ["µ", "Å", "°", "±", "×", "·", "²", "³", "⁻", "¹", "⁰", "₀", "₁", "₂", "₃", "α", "β", "γ", "δ", "ε", "θ", "λ", "µ", "π", "σ", "τ", "φ", "ω", "Δ", "Ω", "→", "←", "↔", "≈", "≤", "≥", "∼", "∞", "‰", "′"];
const QUICK = ["#000000", "#ffffff", "#e5484d", "#f5d90a", "#30a46c", "#2f81f7"];
const ALIGNS: { how: Align; icon: string }[] = [
  { how: "left", icon: "⇤" }, { how: "hcenter", icon: "↔" }, { how: "right", icon: "⇥" },
  { how: "top", icon: "⤒" }, { how: "vcenter", icon: "↕" }, { how: "bottom", icon: "⤓" },
];
const TURNS = [{ how: "flipH", icon: "⇋", key: "ie.flipH" }, { how: "flipV", icon: "⇵", key: "ie.flipV" }, { how: "rot90", icon: "↻", key: "ie.rotate90" }] as const;

const Sep = () => <span className="h-5 w-px shrink-0 bg-line" />;

function Num({ label, value, min, max, step = 1, suffix, onLive, onDone }: { label: string; value: number; min: number; max: number; step?: number; suffix?: string; onLive: (v: number) => void; onDone: () => void }) {
  return (
    <label className="flex shrink-0 items-center gap-1" title={label}>
      <span className="text-muted">{label}</span>
      <input type="number" min={min} max={max} step={step} value={Math.round(value * 100) / 100}
        className="num h-6 w-14 rounded border border-line bg-bg px-1 text-[12px]"
        onChange={(e) => { const v = Number(e.target.value); if (Number.isFinite(v)) onLive(Math.min(max, Math.max(min, v))); }}
        onBlur={onDone} onPointerUp={onDone} onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") onDone(); }} />
      {suffix ? <span className="text-muted">{suffix}</span> : null}
    </label>
  );
}

function Flag({ on, title, children, onClick }: { on: boolean; title: string; children: ReactNode; onClick: () => void }) {
  return (
    <button type="button" title={title} aria-label={title} aria-pressed={on} onClick={onClick}
      className={`h-6 min-w-6 shrink-0 rounded border px-1 text-[12px] ${on ? "border-accent bg-accent/20 text-ink" : "border-line text-muted hover:text-ink"}`}>{children}</button>
  );
}

function ColorChip({ label, value, allowNone, onChange }: { label: string; value: string | null; allowNone?: boolean; onChange: (c: string | null) => void }) {
  const { t } = useI18n();
  return (
    <span className="flex shrink-0 items-center gap-1">
      <span className="text-muted">{label}</span>
      <Popup title={value ? colorName(value, t) : t("ie.none")} label={label} className="flex items-center gap-1 p-1.5" buttonClass="h-5 w-7 shrink-0 rounded border border-line"
        button={<span className="block h-full w-full rounded-[3px]" style={{ background: value ?? "repeating-linear-gradient(45deg,#555 0 3px,transparent 3px 6px)" }} />}>
        {(close) => (
          <>
            {allowNone ? <button type="button" className="h-6 rounded border border-line px-1.5 text-[11px]" onClick={() => { onChange(null); close(); }}>{t("ie.none")}</button> : null}
            {QUICK.map((c) => <button key={c} type="button" title={colorName(c, t)} aria-label={colorName(c, t)} className="h-6 w-6 rounded border border-line" style={{ background: c }} onClick={() => { onChange(c); close(); }} />)}
            <input type="color" aria-label={label} title={t("ie.moreColors")} value={value ?? "#000000"} className="h-6 w-8" onChange={(e) => onChange(e.target.value)} />
          </>
        )}
      </Popup>
    </span>
  );
}

/** 글자 기호 판: 캔버스에서 글자를 고치는 중이면 커서 자리에, 아니면 고른 글자 끝에 붙인다. */
function Symbols({ onAppend }: { onAppend: (c: string) => void }) {
  const { t } = useI18n();
  const insert = (c: string) => {
    const el = document.activeElement;
    if (el instanceof HTMLTextAreaElement) {
      el.setRangeText(c, el.selectionStart, el.selectionEnd, "end");
      el.dispatchEvent(new Event("input", { bubbles: true }));
    } else onAppend(c);
  };
  return (
    <Popup button={<>Ω {t("ie.symbols")}</>} title={t("ie.insertSymbol")} className="grid w-64 grid-cols-10 gap-0.5 p-1.5" buttonClass="h-6 shrink-0 rounded border border-line px-1.5 text-[12px] text-muted hover:text-ink">
      {() => SYMBOLS.map((c, i) => (
        <button key={i} type="button" className="h-6 rounded border border-line text-[12px] hover:border-accent" onMouseDown={(e) => e.preventDefault()} onClick={() => insert(c)}>{c}</button>
      ))}
    </Popup>
  );
}

/** 정렬 · 뒤집기 · 90° 돌리기: 아이콘만으로는 알기 어려워 이름과 같이 한곳에. */
function Arrange({ many, onAlign, onTurn }: { many: boolean; onAlign: (how: Align) => void; onTurn: (how: "flipH" | "flipV" | "rot90") => void }) {
  const { t } = useI18n();
  const row = "flex items-center gap-2 px-2.5 py-1 text-left hover:bg-panel-2";
  return (
    <Popup button={<>{t("ie.arrange")} ▾</>} title={t("ie.arrangeHelp")} className="flex w-60 flex-col py-1" buttonClass="h-6 shrink-0 rounded border border-line px-1.5 text-muted hover:text-ink">
      {() => (
        <>
          <span className="px-2.5 pb-1 text-[11px] text-muted">{many ? t("ie.alignToSelection") : t("ie.alignToImage")}</span>
          {ALIGNS.map((a) => (
            <button key={a.how} type="button" className={row} onClick={() => onAlign(a.how)}><span className="w-4 text-center">{a.icon}</span>{t(`ie.align.${a.how}` as MessageKey)}</button>
          ))}
          <span className="my-1 h-px bg-line" />
          {TURNS.map((a) => (
            <button key={a.how} type="button" className={row} onClick={() => onTurn(a.how)}><span className="w-4 text-center">{a.icon}</span>{t(a.key)}</button>
          ))}
        </>
      )}
    </Popup>
  );
}

/**
 * 위쪽 옵션 막대(포토샵처럼): 고른 레이어가 있으면 그 값, 없으면 지금 도구로 새로 그릴 모양.
 * 값을 바꾸면 기본 모양과 고른 레이어가 같이 바뀐다.
 */
export function OptionsBar({ tool, layers, selected, onSelect, style, unit, nodeEditing, onStyle, onLayer, onSettle, onAlign, onDuplicate, onDelete, onTurn, onNodeEdit, onToPath, onDesigns }: {
  tool: Tool;
  layers: Layer[];
  selected: Layer[];
  onSelect: (ids: string[]) => void;
  style: Style;
  /** 축척 단위(축척 막대 길이 옆에). */
  unit: string | null;
  onStyle: (key: StyleKey, value: Style[StyleKey], final: boolean) => void;
  onLayer: (layer: Layer, final: boolean) => void;
  onSettle: () => void;
  onAlign: (how: Align) => void;
  onDuplicate: () => void;
  onDelete: () => void;
  /** 점 고치기 중인지. */
  nodeEditing: boolean;
  onTurn: (how: "flipH" | "flipV" | "rot90") => void;
  onNodeEdit: () => void;
  /** 네모 · 동그라미 · 선 → 패스(점을 고칠 수 있게). */
  onToPath: () => void;
  /** 오른쪽 '디자인 고르기' 탭 열기. */
  onDesigns: () => void;
}) {
  const { t } = useI18n();
  const toolKind = TOOL_KIND[tool];
  const kinds = selected.length ? [...new Set(selected.map((l) => l.kind))] : toolKind ? [toolKind] : [];
  const keys = visibleKeys(kinds);
  const shaded = isShaded(selected);
  const v = <K extends StyleKey>(k: K) => (shaded && k === "fill" ? baseColor(selected) : styleValue(selected, style, k)) as Style[K];
  const set = (k: StyleKey, value: Style[StyleKey], final = true) => onStyle(k, value, final);
  const single = selected.length === 1 ? selected[0] : null;
  const textTarget = selected.find((l) => l.kind === "text");

  return (
    <div className="flex h-9 shrink-0 items-center gap-2.5 overflow-x-auto border-b border-line bg-panel px-3 text-[12px]">
      <span className="shrink-0 font-semibold">
        {selected.length ? (single ? t(`ie.kind.${single.kind}` as MessageKey) : t("ie.selectedMany", { count: selected.length })) : t(`ie.tool.${tool}` as MessageKey)}
      </span>
      {keys.length ? <Sep /> : <span className="truncate text-muted">{t(`ie.toolHelp.${tool}` as MessageKey)}</span>}
      {keys.includes("color") && !shaded ? <ColorChip label={t("ie.color")} value={v("color")} onChange={(c) => c && set("color", c)} /> : null}
      {keys.includes("width") ? <Num label={t("ie.width")} value={v("width")} min={0} max={500} onLive={(x) => set("width", x, false)} onDone={onSettle} /> : null}
      {keys.includes("head") ? <Num label={t("ie.head")} value={v("head")} min={0} max={1000} onLive={(x) => set("head", x, false)} onDone={onSettle} /> : null}
      {keys.includes("dash") ? <Flag on={v("dash")} title={t("ie.dash")} onClick={() => set("dash", !v("dash"))}>┄</Flag> : null}
      {keys.includes("both") ? <Flag on={v("both")} title={t("ie.both")} onClick={() => set("both", !v("both"))}>↔</Flag> : null}
      {keys.includes("font") ? (
        <select aria-label={t("ie.font")} value={v("font")} onChange={(e) => set("font", e.target.value as FontKey)}
          className="h-6 shrink-0 rounded border border-line bg-bg px-1 text-[12px]">
          {(["sans", "arial", "serif"] as const).map((f) => <option key={f} value={f}>{t(`ie.font.${f}` as MessageKey)}</option>)}
        </select>
      ) : null}
      {keys.includes("size") ? <Num label={t("ie.size")} value={v("size")} min={4} max={2000} suffix="px" onLive={(x) => set("size", x, false)} onDone={onSettle} /> : null}
      {keys.includes("bold") ? <Flag on={v("bold")} title={t("ie.bold")} onClick={() => set("bold", !v("bold"))}><b>B</b></Flag> : null}
      {keys.includes("italic") ? <Flag on={v("italic")} title={t("ie.italic")} onClick={() => set("italic", !v("italic"))}><i>I</i></Flag> : null}
      {keys.includes("background") ? <ColorChip label={t("ie.textBackgroundShort")} value={v("background")} allowNone onChange={(c) => set("background", c)} /> : null}
      {keys.includes("fill") ? <ColorChip label={t("ie.fill")} value={v("fill")} allowNone onChange={(c) => set("fill", c)} /> : null}
      {kinds.length === 1 && kinds[0] === "text" ? <Symbols onAppend={(c) => textTarget?.kind === "text" && onLayer({ ...textTarget, text: textTarget.text + c }, true)} /> : null}
      {single?.kind === "scale_bar" ? (
        <>
          <Num label={t("ie.length")} value={single.length} min={0.000001} max={1e12} step={0.1} suffix={unit ?? ""} onLive={(x) => x > 0 && onLayer({ ...single, length: x }, false)} onDone={onSettle} />
          <Num label={t("ie.thickness")} value={single.thickness} min={1} max={1000} onLive={(x) => onLayer({ ...single, thickness: x }, false)} onDone={onSettle} />
          <Num label={t("ie.labelSize")} value={single.label_size} min={4} max={2000} onLive={(x) => onLayer({ ...single, label_size: x }, false)} onDone={onSettle} />
          <Flag on={single.show_label} title={t("ie.showLabel")} onClick={() => onLayer({ ...single, show_label: !single.show_label }, true)}>Aa</Flag>
        </>
      ) : null}
      {single?.kind === "inset" ? (
        <>
          <Flag on={single.show_source} title={t("ie.showSource")} onClick={() => onLayer({ ...single, show_source: !single.show_source }, true)}>⬚</Flag>
          <span className="num shrink-0 text-muted">{t("ie.insetZoom", { zoom: (single.w / single.sw).toFixed(1) })}</span>
        </>
      ) : null}
      {tool === "shape" && !selected.length ? (
        <select aria-label={t("ie.tool.shape")} value={style.shape} onChange={(e) => set("shape", e.target.value as ShapePreset)}
          className="h-6 shrink-0 rounded border border-line bg-bg px-1 text-[12px]">
          {SHAPES.map((k) => <option key={k} value={k}>{t(`ie.shape.${k}` as MessageKey)}</option>)}
        </select>
      ) : null}
      {single?.kind === "text" || single?.kind === "image" ? (
        <Num label={t("ie.rotation")} value={single.rotation ?? 0} min={-360} max={360} suffix="°" onLive={(x) => onLayer({ ...single, rotation: x }, false)} onDone={onSettle} />
      ) : null}
      {single && (single.kind === "path" || single.kind === "rect" || single.kind === "ellipse" || single.kind === "line") ? (
        <button type="button" title={t("ie.editNodesHelp")} aria-pressed={nodeEditing} onClick={onNodeEdit}
          className={`h-6 shrink-0 rounded border px-1.5 ${nodeEditing ? "border-accent bg-accent/20 text-ink" : "border-line text-muted hover:text-ink"}`}>{t("ie.editNodes")}</button>
      ) : null}
      {selected.some((l) => l.kind === "rect" || l.kind === "ellipse" || l.kind === "line") ? (
        <button type="button" title={t("ie.toPathHelp")} onClick={onToPath} className="h-6 shrink-0 rounded border border-line px-1.5 text-muted hover:text-ink">{t("ie.toPath")}</button>
      ) : null}
      {keys.includes("opacity") ? <Num label={t("ie.opacity")} value={Math.round(v("opacity") * 100)} min={0} max={100} suffix="%" onLive={(x) => set("opacity", x / 100, false)} onDone={onSettle} /> : null}
      {selected.length ? (
        <span className="ml-auto flex shrink-0 items-center gap-1">
          <SelectSame layers={layers} selected={selected} onSelect={onSelect} />
          <button type="button" title={t("ds.help")} onClick={onDesigns} className="h-6 rounded border border-accent/60 px-1.5 text-ink hover:bg-accent/15">{t("ds.open")}</button>
          <Arrange many={selected.length > 1} onAlign={onAlign} onTurn={onTurn} />
          <Sep />
          <button type="button" title="Ctrl+D" onClick={onDuplicate} className="h-6 rounded border border-line px-1.5 text-muted hover:text-ink">{t("ie.duplicate")}</button>
          <button type="button" title="Delete" onClick={onDelete} className="h-6 rounded border border-err/50 px-1.5 text-err hover:bg-err/10">{t("common.delete")}</button>
        </span>
      ) : null}
    </div>
  );
}

