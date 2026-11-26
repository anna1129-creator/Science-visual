"use client";

import { Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Animation, Effects } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { NumberField } from "../inspector/NumberField";
import { emptyEffects } from "../state/defaults";

/** 영상 효과 켜고 끄기(렌더에만 쓰임, 모양 값은 그대로). 장면 전환 시각은 줄거리에서 오고 여기서 고칠 수 있다. */
export function EffectsSection({ anim, setAnim }: { anim: Animation; setAnim: (change: (a: Animation) => Animation) => void }) {
  const { t } = useI18n();
  const fx = anim.effects ?? emptyEffects();
  const set = (patch: Partial<Effects>) => setAnim((a) => ({ ...a, effects: { ...(a.effects ?? emptyEffects()), ...patch } }));
  const cuts = anim.cuts ?? [];
  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("effects.title")}</h3>
      <div className="grid gap-x-4 gap-y-1 md:grid-cols-4">
        <Toggle label={t("effects.scaleBar")} checked={fx.scale_bar} onChange={(scale_bar) => set({ scale_bar })} />
        <div className="flex flex-col gap-1">
          <Toggle label={t("effects.fadeCuts")} checked={fx.fade_cuts} onChange={(fade_cuts) => set({ fade_cuts })} />
          {fx.fade_cuts ? (
            <NumberField label={t("effects.fadeSeconds")} value={fx.fade_seconds} min={0.1} max={3} step={0.05}
              check={(v) => (v <= 0 || v > 3 ? "inspector.invalidNumber" : null)} onCommit={(fade_seconds) => set({ fade_seconds })} />
          ) : null}
        </div>
        <div className="flex flex-col gap-1">
          <Toggle label={t("effects.dust")} checked={fx.dust} onChange={(dust) => set({ dust })} />
          {fx.dust ? (
            <NumberField label={t("effects.dustCount")} value={fx.dust_count} min={0} max={600} step={10}
              check={(v) => (!Number.isInteger(v) || v < 0 || v > 600 ? "inspector.invalidNumber" : null)} onCommit={(dust_count) => set({ dust_count })} />
          ) : null}
        </div>
        <div className="flex flex-col gap-1">
          <Toggle label={t("effects.lightSweep")} checked={fx.light_sweep} onChange={(light_sweep) => set({ light_sweep })} />
          {fx.light_sweep ? (
            <NumberField label={t("effects.sweepDegrees")} value={fx.sweep_degrees} min={0} max={180} step={5}
              check={(v) => (v < 0 || v > 180 ? "inspector.invalidNumber" : null)} onCommit={(sweep_degrees) => set({ sweep_degrees })} />
          ) : null}
        </div>
      </div>
      <p className="text-[11px] text-muted">
        {t("effects.cuts", { cuts: cuts.length ? cuts.map((c) => formatNumber(c, 3)).join(", ") : "—" })} · {t("effects.help")}
      </p>
    </section>
  );
}
