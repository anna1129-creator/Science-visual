"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Dataset, SceneObject, Series } from "@/lib/api/types";
import { clamp, formatNumber } from "@/lib/format";
import { useEditor } from "../state/store";
import { updateObject } from "../state/sceneOps";
import { nextStep, timeSteps } from "../analysis/timeSteps";
import { NumberField } from "./NumberField";
import { Section } from "./sections";

/** 시간: CSV 시각 · 시계열 단계. 시각 사이는 보간하지 않는다. */
export function TimeSection({ object, dataset, series }: { object: SceneObject; dataset: Dataset | undefined; series: Series | null }) {
  const { t } = useI18n();
  const edit = useEditor((s) => s.edit);
  const [playing, setPlaying] = useState(false);
  const [fps, setFps] = useState(2);
  const steps = timeSteps(object.data!, dataset, series);
  const count = steps?.labels.length ?? 0;

  /** 단계 옮기기. 연달아 눌러도 맞게 늘 최신 단계에서 계산한다. */
  const move = (to: (current: number) => number) => {
    edit((s) => {
      const current = s.objects.find((o) => o.id === object.id);
      if (!current?.data || !count) return s;
      const k = nextStep(to(current.data.time_index), count, 0);
      const data = series ? { ...current.data, time_index: k, dataset_id: series.dataset_ids[k] } : { ...current.data, time_index: k };
      return updateObject(s, object.id, { data });
    });
  };
  const go = (index: number) => move(() => index);

  useEffect(() => {
    if (!playing || count < 2) return;
    const timer = window.setInterval(() => move((k) => k + 1), 1000 / fps);
    return () => window.clearInterval(timer);
  }, [playing, fps, count]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!steps || count < 2) return null;
  const index = clamp(object.data!.time_index, 0, count - 1);
  const label = steps.values[index] === null ? t("time.step", { index: index + 1, count }) : `${steps.name} = ${formatNumber(steps.values[index])}`;
  return (
    <Section title={t("time.title")}>
      <div className="num text-[12px] font-medium">{label}</div>
      <input type="range" aria-label={t("time.title")} min={0} max={count - 1} step={1} value={index} onChange={(e) => go(Number(e.target.value))} />
      <div className="flex gap-1">
        <Button onClick={() => move((k) => k - 1)} aria-label={t("time.previous")}>
          ◀
        </Button>
        <Button variant="primary" onClick={() => setPlaying((p) => !p)}>
          {playing ? t("time.pause") : t("time.play")}
        </Button>
        <Button onClick={() => move((k) => k + 1)} aria-label={t("time.next")}>
          ▶
        </Button>
        <span className="num ml-auto self-center text-[11px] text-muted">{t("time.step", { index: index + 1, count })}</span>
      </div>
      <NumberField label="FPS" value={fps} min={1} max={30} step={1} check={(v) => (v >= 1 && v <= 30 ? null : "inspector.invalidNumber")} onCommit={setFps} />
      <p className="text-[11px] text-muted">{t("time.noInterpolation")}</p>
      {series ? <p className="text-[11px] text-muted">{series.time_source === "field" ? t("time.seriesRange") : t("time.orderOnly")}</p> : null}
    </Section>
  );
}
