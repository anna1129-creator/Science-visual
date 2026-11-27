"use client";

import { Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { SceneObject } from "@/lib/api/types";
import { NumberField } from "@/features/editor/inspector/NumberField";

/** 그린 선(관)의 굵기 · 부드럽게 · 닫기. 점 위치는 그린 그대로 둔다(다시 그리려면 새로 그림). */
export function TubeFields({ object, patch }: { object: SceneObject; patch: (p: Partial<SceneObject>) => void }) {
  const { t } = useI18n();
  const shape = object.shape;
  if (shape?.kind !== "tube" || !shape.tube) return null;
  const tube = shape.tube;
  const set = (p: Partial<typeof tube>) => patch({ shape: { ...shape, tube: { ...tube, ...p } } });
  return (
    <div className="flex flex-col gap-1 px-2 text-[12px]">
      <span className="text-[11px] text-muted">{t("draw.points", { count: tube.points.length })}</span>
      <NumberField label={t("draw.radius")} value={tube.radius} min={0} max={Math.max(1, tube.radius * 100)} step={tube.radius / 10} check={(v) => (v <= 0 ? "inspector.invalidNumber" : null)} onCommit={(radius) => set({ radius })} />
      <Toggle label={t("draw.smooth")} checked={tube.smooth} onChange={(smooth) => set({ smooth })} />
      <Toggle label={t("draw.closed")} checked={tube.closed} onChange={(closed) => set({ closed })} />
    </div>
  );
}
