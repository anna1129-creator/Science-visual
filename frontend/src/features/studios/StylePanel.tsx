"use client";

import { Button, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { COLOR_MAPS, type Animation, type Caption, type ColorMapName, type MeasuredMetal, type SceneObject } from "@/lib/api/types";
import { CAPTION_DEFAULT_LENGTH } from "@/features/editor/animation/evaluate";
import { emptyEffects } from "@/features/editor/state/defaults";
import { useEditor } from "@/features/editor/state/store";

const BACKGROUNDS = ["#0d1117", "#111827", "#1b2a3a", "#0b2530", "#2a2a2a", "#ffffff", "#f3f4f6", "#e8eef6"];
const OBJECT_COLORS = ["#9aa4b2", "#d4af37", "#c0c0c0", "#b87333", "#4fb3ff", "#43cf94", "#e0605e", "#b48cff", "#f2c14e", "#ffffff"];
const METALS: MeasuredMetal[] = ["Au", "Ag", "Pd", "Pt"];

function Swatches({ colors, value, onPick, label }: { colors: string[]; value: string; onPick: (color: string) => void; label: string }) {
  return (
    <div className="flex flex-wrap items-center gap-1" aria-label={label}>
      {colors.map((c) => (
        <button
          key={c}
          type="button"
          title={c}
          aria-label={`${label} ${c}`}
          onClick={() => onPick(c)}
          className={`h-5 w-5 rounded border ${value.toLowerCase() === c ? "ring-2 ring-accent" : "border-line"}`}
          style={{ background: c }}
        />
      ))}
      <input type="color" aria-label={label} className="h-6 w-8 cursor-pointer rounded border border-line bg-transparent" value={value} onChange={(e) => onPick(e.target.value)} />
    </div>
  );
}

/**
 * 글자 · 색(모든 모드 공통): 화면에 나오는 글을 바로 고치고 켜고 끄기, 배경 · 물체 색을 견본에서 고르기.
 * 바꾸는 것은 보기 설정뿐이고 구조 값 · 데이터 값은 건드리지 않는다.
 */
export function StylePanel() {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const edit = useEditor((s) => s.edit);
  const time = useEditor((s) => s.timeline.time);
  const anim = scene.animation;
  const captions = anim.captions ?? [];
  const fx = anim.effects ?? emptyEffects();
  const captionsOn = anim.captions_on !== false;

  const setAnim = (change: (a: Animation) => Animation) => edit((s) => ({ ...s, animation: change(s.animation) }));
  const changeCaption = (index: number, patch: Partial<Caption>) =>
    setAnim((a) => ({ ...a, captions: (a.captions ?? []).map((c, i) => (i === index ? { ...c, ...patch } : c)) }));
  const removeCaption = (index: number) => setAnim((a) => ({ ...a, captions: (a.captions ?? []).filter((_, i) => i !== index) }));
  const addCaption = () =>
    setAnim((a) => {
      const start = Math.min(time, Math.max(0, a.duration - 0.5));
      const caption: Caption = { start, end: Math.min(a.duration, start + CAPTION_DEFAULT_LENGTH), title: t("timeline.captionNew"), subtitle: "", place: "lower_left", visible: true };
      return { ...a, captions: [...(a.captions ?? []), caption].sort((x, y) => x.start - y.start) };
    });
  const changeObject = (id: string, change: (o: SceneObject) => SceneObject) =>
    edit((s) => ({ ...s, objects: s.objects.map((o) => (o.id === id ? change(o) : o)) }));

  const colored = scene.objects.filter((o) => o.type === "geometry" || (o.type === "dataset" && o.data && !o.data.variable));
  const mapped = scene.objects.filter((o) => (o.type === "dataset" || o.type === "analysis") && o.data?.variable);

  return (
    <div className="flex flex-col gap-3 p-2 text-[12px]">
      <section className="flex flex-col gap-1.5">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("style.show")}</h3>
        <Toggle label={t("style.grid")} checked={scene.view.grid} onChange={(grid) => edit((s) => ({ ...s, view: { ...s.view, grid } }))} />
        <Toggle label={t("style.axes")} checked={scene.view.axes} onChange={(axes) => edit((s) => ({ ...s, view: { ...s.view, axes } }))} />
        <p className="text-[11px] text-muted">{t("style.helpersNote")}</p>
        <Toggle label={t("style.floor")} checked={fx.floor !== false} onChange={(floor) => setAnim((a) => ({ ...a, effects: { ...(a.effects ?? emptyEffects()), floor } }))} />
        <p className="text-[11px] text-muted">{t("style.floorNote")}</p>
      </section>

      <section className="flex flex-col gap-1.5">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("style.texts")}</h3>
        <Toggle label={t("style.captionsOn")} checked={captionsOn} onChange={(on) => setAnim((a) => ({ ...a, captions_on: on }))} />
        <Toggle label={t("effects.scaleBar")} checked={fx.scale_bar} onChange={(scale_bar) => setAnim((a) => ({ ...a, effects: { ...(a.effects ?? emptyEffects()), scale_bar } }))} />
        {captions.length === 0 ? <p className="text-[11px] text-muted">{t("timeline.noCaptions")}</p> : null}
        {captions.map((c, i) => (
          <div key={i} className={`flex flex-col gap-1 rounded border border-line p-1.5 ${c.visible === false || !captionsOn ? "opacity-55" : ""}`}>
            <div className="flex items-center gap-1">
              <input type="checkbox" aria-label={t("style.captionVisible")} checked={c.visible !== false} onChange={(e) => changeCaption(i, { visible: e.target.checked })} />
              <span className="num text-[10px] text-muted">
                {c.start.toFixed(1)}–{c.end.toFixed(1)} s
              </span>
              <button type="button" className="ml-auto text-[11px] text-muted hover:text-err" onClick={() => removeCaption(i)}>
                {t("timeline.captionRemove")}
              </button>
            </div>
            <TextInput aria-label={t("timeline.captionTitle")} value={c.title} maxLength={160} onChange={(e) => changeCaption(i, { title: e.target.value || " " })} />
            <TextInput aria-label={t("timeline.captionSubtitle")} placeholder={t("timeline.captionSubtitle")} value={c.subtitle} maxLength={240} onChange={(e) => changeCaption(i, { subtitle: e.target.value })} />
          </div>
        ))}
        <div>
          <Button onClick={addCaption}>{t("timeline.addCaption")}</Button>
        </div>
      </section>

      <section className="flex flex-col gap-1.5">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("style.colors")}</h3>
        <span className="text-muted">{t("style.background")}</span>
        <Swatches colors={BACKGROUNDS} value={scene.view.background} label={t("style.background")} onPick={(background) => edit((s) => ({ ...s, view: { ...s.view, background } }))} />
        {colored.map((o) => (
          <div key={o.id} className="flex flex-col gap-1">
            <span className="truncate text-muted" title={o.name}>{o.name}</span>
            <Swatches colors={OBJECT_COLORS} value={o.material.base_color} label={o.name} onPick={(base_color) => changeObject(o.id, (x) => ({ ...x, material: { ...x.material, base_color } }))} />
            {o.material.measured_metal ? (
              <label className="flex items-center gap-1 text-[11px]">
                {t("style.metal")}
                <Select value={o.material.measured_metal} onChange={(e) => changeObject(o.id, (x) => ({ ...x, material: { ...x.material, measured_metal: e.target.value as MeasuredMetal } }))}>
                  {METALS.map((m) => (
                    <option key={m} value={m}>{t(`chiral.choice.material.${m}`)}</option>
                  ))}
                </Select>
              </label>
            ) : null}
          </div>
        ))}
        {mapped.map((o) => (
          <label key={o.id} className="flex items-center gap-1">
            <span className="min-w-0 flex-1 truncate text-muted" title={o.name}>{o.name}</span>
            <Select value={o.data!.color_map} onChange={(e) => changeObject(o.id, (x) => ({ ...x, data: { ...x.data!, color_map: e.target.value as ColorMapName } }))}>
              {COLOR_MAPS.map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </Select>
          </label>
        ))}
        <p className="text-[11px] text-muted">{t("style.note")}</p>
      </section>
    </div>
  );
}
