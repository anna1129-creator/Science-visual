"use client";

import { useState } from "react";
import { Button, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { NEUTRAL, TINTS, type Adjust, type EditOp, type Tint } from "../types";
import { Histogram, Section, Slider } from "./common";

/** 보정을 적용할 곳: 고른 요소 · 열어 둔 장면 · 그린 요소 모두(빈 종이 위에 그린 그림) · 바탕 사진. */
export type AdjustScope = { kind: "selected" | "scene" | "drawn" | "photo"; count: number };

/** 보정 + 회전 · 뒤집기 · 여백. 요소를 골랐으면 고른 것에만 적용된다. */
export function AdjustPanel({ scope, adjust, hist, paperToned, onPaperReset, onAdjust, onSettle, onAuto, onGeometry, onTurn }: {
  scope: AdjustScope;
  adjust: Adjust;
  hist: Uint32Array | null;
  onAdjust: (patch: Partial<Adjust>, final?: boolean) => void;
  onSettle: () => void;
  onAuto: () => void;
  onGeometry: (op: EditOp) => void;
  /** 고른 요소만 돌리기 · 뒤집기. */
  onTurn: (how: "flipH" | "flipV" | "rot90" | "rot270") => void;
  /** 빈 종이(바탕)에 보정이 들어 있으면 종이 색이 바뀌어 있다: 되돌리는 단추를 보여 준다. */
  paperToned: boolean;
  onPaperReset: () => void;
}) {
  const { t } = useI18n();
  const [padPx, setPadPx] = useState(40);
  const [padColor, setPadColor] = useState("#ffffff");
  const photo = scope.kind === "photo", picked = scope.kind === "selected";
  return (
    <>
      <p role="status" className={`border-b border-line px-3 py-2 text-[12px] ${picked ? "bg-accent/10 font-medium text-ink" : "text-muted"}`}>{t(`ie.scope.${scope.kind}` as MessageKey, { count: scope.count })}</p>
      {paperToned && !photo ? (
        <div className="flex items-center gap-2 border-b border-line px-3 py-2 text-[11px] text-warn"><span className="min-w-0 flex-1">{t("ie.paperToned")}</span><Button onClick={onPaperReset}>{t("ie.paperReset")}</Button></div>
      ) : null}
      <Section title={t("ie.levels")} right={<button type="button" className="text-[11px] text-muted hover:underline" onClick={() => onAdjust({ ...NEUTRAL }, true)}>{t("ie.reset")}</button>}>
        {photo && hist ? <Histogram data={hist} black={adjust.black} white={adjust.white} /> : null}
        <Slider label={t("ie.black")} value={adjust.black} min={0} max={254} onLive={(v) => onAdjust({ black: Math.min(v, adjust.white - 1) })} onDone={onSettle} />
        <Slider label={t("ie.white")} value={adjust.white} min={1} max={255} onLive={(v) => onAdjust({ white: Math.max(v, adjust.black + 1) })} onDone={onSettle} />
        {photo ? <div><Button onClick={onAuto} title={t("ie.autoLevelsHelp")}>{t("ie.autoLevels")}</Button></div> : null}
      </Section>
      <Section title={t("ie.tone")}>
        <Slider label={t("ie.brightness")} value={adjust.brightness} min={-100} max={100} onLive={(v) => onAdjust({ brightness: v })} onDone={onSettle} />
        <Slider label={t("ie.contrast")} value={adjust.contrast} min={-100} max={100} onLive={(v) => onAdjust({ contrast: v })} onDone={onSettle} />
        <Slider label={t("ie.gamma")} value={adjust.gamma} min={0.2} max={5} step={0.05} onLive={(v) => onAdjust({ gamma: v })} onDone={onSettle} />
        <Slider label={t("ie.saturation")} value={adjust.saturation} min={-100} max={100} onLive={(v) => onAdjust({ saturation: v })} onDone={onSettle} />
        <div className="flex flex-wrap gap-2">
          <Toggle label={t("ie.grayscale")} checked={adjust.grayscale} onChange={(v) => onAdjust({ grayscale: v }, true)} />
          <Toggle label={t("ie.invert")} checked={adjust.invert} onChange={(v) => onAdjust({ invert: v }, true)} />
        </div>
        <label className="flex items-center gap-1 text-[11px]"><span className="w-14 shrink-0 text-muted">{t("ie.tint")}</span>
          <Select value={adjust.tint} onChange={(e) => onAdjust({ tint: e.target.value as Tint }, true)}>
            <option value="none">{t("ie.none")}</option>
            {(Object.keys(TINTS) as (keyof typeof TINTS)[]).map((k) => <option key={k} value={k}>{t(`ie.tint.${k}` as MessageKey)}</option>)}
          </Select>
        </label>
        <p className="text-[11px] text-muted">{t(photo ? "ie.adjustNote" : "ie.adjustLayerNote")}</p>
      </Section>
      <Section title={t(picked ? "ie.turnPicked" : "ie.canvas")}>
        <div className="flex flex-wrap gap-1">
          <Button onClick={() => (picked ? onTurn("rot270") : onGeometry({ kind: "rotate", turns: 3 }))}>{t("ie.rotateLeft")}</Button>
          <Button onClick={() => (picked ? onTurn("rot90") : onGeometry({ kind: "rotate", turns: 1 }))}>{t("ie.rotateRight")}</Button>
          <Button onClick={() => (picked ? onTurn("flipH") : onGeometry({ kind: "flip", axis: "h" }))}>{t("ie.flipH")}</Button>
          <Button onClick={() => (picked ? onTurn("flipV") : onGeometry({ kind: "flip", axis: "v" }))}>{t("ie.flipV")}</Button>
        </div>
        {picked ? null : <div className="flex items-center gap-1 text-[11px]">
          <span className="shrink-0 text-muted">{t("ie.pad")}</span>
          <div className="w-16"><TextInput type="number" min={1} max={20000} value={padPx} onChange={(e) => setPadPx(Math.max(1, Math.min(20000, Math.round(Number(e.target.value) || 1))))} /></div>
          <span>px</span>
          <input type="color" aria-label={t("ie.color")} value={padColor} onChange={(e) => setPadColor(e.target.value)} className="h-5 w-8" />
          <Button onClick={() => onGeometry({ kind: "pad", top: padPx, right: padPx, bottom: padPx, left: padPx, color: padColor })}>{t("ie.addPad")}</Button>
        </div>}
      </Section>
    </>
  );
}
