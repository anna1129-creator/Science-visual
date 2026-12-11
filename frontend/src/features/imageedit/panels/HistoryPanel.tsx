"use client";

import { Badge, Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { isPartial, type Calibration, type EditOp } from "../types";
import { Section, Slider } from "./common";

/** 편집 기록(픽셀 편집 목록, 원본은 그대로) + 축척. */
export function HistoryPanel({ ops, locked, calibration, onOps, onLiveOps, onSettle, onCalibration, onMeasure }: {
  ops: EditOp[];
  locked: boolean;
  calibration: Calibration | null;
  onOps: (ops: EditOp[]) => void;
  onLiveOps: (ops: EditOp[]) => void;
  onSettle: () => void;
  onCalibration: (c: Calibration | null) => void;
  onMeasure: () => void;
}) {
  const { t } = useI18n();
  const swatches = ["#000000", "#ffffff"];
  return (
    <>
      <Section title={t("ie.scale")}>
        {calibration ? (
          <div className="flex items-center gap-1 text-[11px]">
            <span className="num">{t("ie.scaleIs", { value: Number(calibration.pixel_size.toPrecision(4)), unit: calibration.unit })}</span>
            <button type="button" className="ml-auto text-muted hover:underline" onClick={() => onCalibration(null)}>{t("common.delete")}</button>
          </div>
        ) : <p className="text-[11px] text-muted">{t("ie.noScale")}</p>}
        <div><Button onClick={onMeasure}>{t("ie.tool.measure")}</Button></div>
      </Section>
      <Section title={t("ie.ops")}>
        {ops.length === 0 ? <p className="text-[11px] text-muted">{t("ie.noOps")}</p> : null}
        {ops.map((op, i) => (
          <div key={i} className="flex flex-col gap-1 rounded border border-line p-1">
            <div className="flex items-center gap-1">
              <span className="num text-muted">{i + 1}.</span>
              <span>{t(`ie.op.${op.kind}` as MessageKey)}</span>
              {isPartial(op) ? <Badge tone={locked ? "err" : "warn"}>{t("ie.partialBadge")}</Badge> : null}
              <button type="button" className="ml-auto text-[11px] text-muted hover:text-err" onClick={() => onOps(ops.filter((_, k) => k !== i))}>{t("common.delete")}</button>
            </div>
            {op.kind === "region_adjust" ? (
              <>
                <Slider label={t("ie.brightness")} value={op.brightness} min={-100} max={100} onLive={(v) => onLiveOps(ops.map((o, k) => (k === i ? { ...op, brightness: v } : o)))} onDone={onSettle} />
                <Slider label={t("ie.contrast")} value={op.contrast} min={-100} max={100} onLive={(v) => onLiveOps(ops.map((o, k) => (k === i ? { ...op, contrast: v } : o)))} onDone={onSettle} />
              </>
            ) : null}
            {op.kind === "erase" ? (
              <div className="flex items-center gap-1">
                {swatches.map((c) => <button key={c} type="button" aria-label={c} className={`h-5 w-5 rounded border ${op.color === c ? "ring-2 ring-accent" : "border-line"}`} style={{ background: c }} onClick={() => onOps(ops.map((o, k) => (k === i ? { ...op, color: c } : o)))} />)}
                <input type="color" aria-label={t("ie.color")} value={op.color} className="h-5 w-8" onChange={(e) => onOps(ops.map((o, k) => (k === i ? { ...op, color: e.target.value } : o)))} />
              </div>
            ) : null}
          </div>
        ))}
        {ops.some((o) => !isPartial(o)) ? <p className="text-[11px] text-muted">{t("ie.opsNote")}</p> : null}
      </Section>
    </>
  );
}
