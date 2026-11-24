"use client";

import { Field, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Handedness, Helix } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { NumberField } from "../inspector/NumberField";
import { helixOverlaps } from "./chirality";

/** 나선 설정: 감긴 방향 · 감은 수 · 반지름 · 간격 · 관 반지름. 범위는 서버 scene.Helix 와 같다. */
export function HelixFields({ helix, onChange }: { helix: Helix; onChange: (helix: Helix) => void }) {
  const { t } = useI18n();
  const set = (patch: Partial<Helix>) => onChange({ ...helix, ...patch });
  const positive = (limit: number) => (v: number) => (v <= 0 || v > limit ? "inspector.invalidNumber" : null);
  const overlaps = helixOverlaps(helix);
  const height = helix.turns * helix.pitch;
  const length = helix.turns * Math.hypot(2 * Math.PI * helix.radius, helix.pitch);
  const angle = (Math.atan2(helix.pitch, 2 * Math.PI * helix.radius) * 180) / Math.PI;
  const n = (v: number) => formatNumber(v, 4);
  return (
    <>
      <Field label={t("helix.handedness")}>
        <Select value={helix.handedness} onChange={(e) => set({ handedness: e.target.value as Handedness })}>
          <option value="right">{t("helix.right")}</option>
          <option value="left">{t("helix.left")}</option>
        </Select>
      </Field>
      <NumberField label={t("helix.turns")} value={helix.turns} min={0.25} max={20} step={0.25} check={positive(50)} onCommit={(turns) => set({ turns })} />
      <NumberField label={t("helix.radius")} value={helix.radius} min={0.05} max={5} step={0.01} check={positive(1000)} onCommit={(radius) => set({ radius })} />
      <NumberField label={t("helix.pitch")} value={helix.pitch} min={0.05} max={5} step={0.01} check={positive(1000)} onCommit={(pitch) => set({ pitch })} />
      <NumberField label={t("helix.tubeRadius")} value={helix.tube_radius} min={0.005} max={1} step={0.005} check={positive(1000)} onCommit={(tube_radius) => set({ tube_radius })} />
      <p className="text-[11px] text-muted">{t("helix.summary", { height: n(height), length: n(length), angle: n(angle) })}</p>
      <p className="text-[11px] text-muted">{t("helix.axisNote")}</p>
      {overlaps.turns ? <Notice tone="warning">{t("helix.overlapTurns")}</Notice> : null}
      {overlaps.axis ? <Notice tone="warning">{t("helix.overlapAxis")}</Notice> : null}
    </>
  );
}
