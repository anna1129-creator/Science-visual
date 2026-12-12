"use client";

import { Button, Field, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Animation, Caption, CaptionPlace } from "@/lib/api/types";
import { NumberField } from "../inspector/NumberField";
import { CAPTION_DEFAULT_LENGTH, captionsAt } from "./evaluate";

const PLACES: CaptionPlace[] = ["lower_left", "lower_center", "upper_left"];

/** 자막 · 제목 목록: 지금 시각에 추가, 글 · 시작 · 끝 · 자리 고치기. 렌더 뒤 그림 위에 얹는다. */
export function CaptionsSection({ anim, time, setAnim, onJump }: { anim: Animation; time: number; setAnim: (change: (a: Animation) => Animation) => void; onJump: (t: number) => void }) {
  const { t } = useI18n();
  const list = anim.captions ?? [];
  const shown = new Set(captionsAt(list, time).map((c) => c.index));
  const change = (index: number, patch: Partial<Caption>) =>
    setAnim((a) => ({ ...a, captions: (a.captions ?? []).map((c, i) => (i === index ? { ...c, ...patch } : c)) }));
  const remove = (index: number) => setAnim((a) => ({ ...a, captions: (a.captions ?? []).filter((_, i) => i !== index) }));
  const add = () =>
    setAnim((a) => {
      const start = Math.min(time, Math.max(0, a.duration - 0.5));
      const caption: Caption = { start, end: Math.min(a.duration, start + CAPTION_DEFAULT_LENGTH), title: t("timeline.captionNew"), subtitle: "", place: "lower_left" };
      return { ...a, captions: [...(a.captions ?? []), caption].sort((x, y) => x.start - y.start) };
    });

  return (
    <section className="flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("timeline.captions")}</h3>
        <Button className="ml-auto" onClick={add}>
          {t("timeline.addCaption")}
        </Button>
      </div>
      {list.length === 0 ? <p className="text-[11px] text-muted">{t("timeline.noCaptions")}</p> : null}
      {list.map((c, i) => (
        <div key={i} className={`grid grid-cols-2 gap-x-2 gap-y-1 rounded border p-2 md:grid-cols-6 ${shown.has(i) ? "border-accent" : "border-line"}`}>
          <div className="col-span-2">
            <Field label={t("timeline.captionTitle")}>
              <TextInput value={c.title} maxLength={160} onChange={(e) => change(i, { title: e.target.value })} />
            </Field>
          </div>
          <div className="col-span-2">
            <Field label={t("timeline.captionSubtitle")}>
              <TextInput value={c.subtitle} maxLength={240} onChange={(e) => change(i, { subtitle: e.target.value })} />
            </Field>
          </div>
          <NumberField
            label={t("timeline.captionStart")}
            value={c.start}
            min={0}
            max={anim.duration}
            step={0.1}
            check={(v) => (v < 0 || v >= anim.duration ? "inspector.invalidNumber" : v >= c.end ? "timeline.captionOrder" : null)}
            onCommit={(start) => change(i, { start })}
          />
          <NumberField
            label={t("timeline.captionEnd")}
            value={c.end}
            min={0}
            max={anim.duration}
            step={0.1}
            check={(v) => (v <= c.start ? "timeline.captionOrder" : v > 3600 ? "inspector.invalidNumber" : null)}
            onCommit={(end) => change(i, { end })}
          />
          <Field label={t("timeline.captionPlace")}>
            <Select value={c.place} onChange={(e) => change(i, { place: e.target.value as CaptionPlace })}>
              {PLACES.map((p) => (
                <option key={p} value={p}>
                  {t(`timeline.place.${p}`)}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex items-end gap-1 md:col-span-5">
            <Button onClick={() => onJump(c.start + Math.min(0.5, (c.end - c.start) / 2))}>{t("timeline.captionJump")}</Button>
            <Button onClick={() => remove(i)}>{t("timeline.captionRemove")}</Button>
          </div>
        </div>
      ))}
      <p className="text-[11px] text-muted">{t("timeline.captionsHelp")}</p>
    </section>
  );
}

/** #rrggbb 배경이 밝은지. */
function isBright(hex?: string): boolean {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(hex ?? "");
  return m !== null && 0.299 * parseInt(m[1], 16) + 0.587 * parseInt(m[2], 16) + 0.114 * parseInt(m[3], 16) > 150;
}

/** 미리 보기 위에 지금 시각의 자막(렌더와 같은 자리 · 나타나고 사라짐). 화면 비율이 렌더와 다르면 자리가 조금 다르다. */
export function CaptionOverlay({ captions, time, background }: { captions: Caption[] | undefined; time: number; /** 화면 배경색. 밝으면 최종 영상처럼 어두운 글자. */ background?: string }) {
  const dark = isBright(background);
  const items = captionsAt(captions ?? [], time);
  if (!items.length) return null;
  const at = (place: CaptionPlace) => items.filter((c) => c.place === place);
  const block = (c: (typeof items)[number], centered: boolean) => (
    <div key={c.index} style={{ opacity: c.alpha }} className={`flex flex-col gap-1 ${centered ? "items-center text-center" : "border-l-[3px] border-[#7ab0ff] pl-3"}`}>
      <div className={`text-[22px] leading-tight font-bold ${dark ? "text-[#161a21] [text-shadow:0_1px_2px_rgba(255,255,255,0.8)]" : "text-white [text-shadow:0_1px_3px_rgba(0,0,0,0.7)]"}`}>{c.title}</div>
      {c.subtitle ? <div className={`text-[13px] ${dark ? "text-[#3e4858] [text-shadow:0_1px_2px_rgba(255,255,255,0.8)]" : "text-[#c4d6f0] [text-shadow:0_1px_2px_rgba(0,0,0,0.7)]"}`}>{c.subtitle}</div> : null}
    </div>
  );
  return (
    <div className="pointer-events-none absolute inset-0">
      <div className="absolute top-[8%] left-[5%] flex flex-col gap-3">{at("upper_left").map((c) => block(c, false))}</div>
      <div className="absolute bottom-[8%] left-[5%] flex flex-col-reverse gap-3">{at("lower_left").map((c) => block(c, false))}</div>
      <div className="absolute right-0 bottom-[8%] left-0 flex flex-col-reverse items-center gap-3">{at("lower_center").map((c) => block(c, true))}</div>
    </div>
  );
}
