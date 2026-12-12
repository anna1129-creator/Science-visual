"use client";

import { useState } from "react";
import { Badge, Button, Select, TextInput } from "@/components/ui";
import { NumberField } from "@/features/editor/inspector/NumberField";
import { findObject, updateObject } from "@/features/editor/state/sceneOps";
import { useEditor } from "@/features/editor/state/store";
import { useI18n } from "@/i18n/I18nProvider";
import type { MeasuredMetal, Scene, SceneObject, Vec3 } from "@/lib/api/types";
import { changeIn, forkIn, onlyHere, retitle, shownIn, stateIn, videoScenes, type ObjectChange, type VideoScene } from "./sceneObjects";

const METALS: MeasuredMetal[] = ["Au", "Ag", "Pd", "Pt"];
const size = (v: number[]) => Math.max(...v.map(Math.abs)) || 1;
const tidy = (v: number) => Math.round(v * 1000) / 1000;

/** 영상의 장면 하나를 열어 그 속의 물체를 하나씩 고친다(이미지 편집기의 '장면' 탭과 같은 흐름). */
export function SceneObjectsPanel({ onShape }: { /** 모양 값 · 재질을 자세히 고치는 칸 열기. */ onShape: () => void }) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const time = useEditor((s) => s.timeline.time);
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  const selectedId = useEditor((s) => s.selectedId);
  const setTimeline = useEditor((s) => s.setTimeline);
  const [openStart, setOpenStart] = useState<number | null>(null);
  const all = videoScenes(scene.animation);
  const at = all.findIndex((s) => openStart !== null && Math.abs(s.start - openStart) < 1e-3);
  const open = all[at];
  const solids = scene.objects.filter((o) => o.type !== "light" && o.type !== "group");
  const title = (s: VideoScene, i: number) => s.title.trim() || (s.index < 0 ? t("vs.whole") : t("sc.defaultName", { n: i + 1 }));
  const go = (s: VideoScene | null) => {
    setOpenStart(s ? s.start : null);
    if (s) setTimeline({ time: (s.start + s.end) / 2, preview: true, playing: false });
  };

  if (!solids.length) return <p className="p-3 text-[12px] text-muted">{t("anim.noObjects")}</p>;
  if (!open) {
    return (
      <div className="flex flex-col gap-2 p-3 text-[12px]">
        <p className="text-[11px] text-muted">{t("vs.help")}</p>
        <ol className="flex flex-col gap-1">
          {all.map((s, i) => (
            <li key={s.start}>
              <button type="button" onClick={() => go(s)} className={`flex w-full flex-col gap-0.5 rounded border px-2 py-1.5 text-left hover:border-accent ${time >= s.start && time < s.end ? "border-accent/60" : "border-line"}`}>
                <span className="flex items-baseline gap-1.5"><b className="num">{i + 1}</b><span className="min-w-0 flex-1 truncate font-medium">{title(s, i)}</span>
                  <span className="num shrink-0 text-[11px] text-muted">{s.start.toFixed(1)}–{s.end.toFixed(1)} s</span></span>
                <span className="truncate text-[11px] text-muted">{solids.filter((o) => shownIn(scene, o, s)).map((o) => o.name).join(" · ") || t("vs.empty")}</span>
              </button>
            </li>
          ))}
        </ol>
      </div>
    );
  }
  const here = solids.filter((o) => shownIn(scene, o, open)), rest = solids.filter((o) => !here.includes(o));
  const change = (id: string, to: ObjectChange) => edit((s) => changeIn(s, id, open, to, onlyHere(s, findObject(s, id)!, open, all)));
  /** 색 · 재질 · 모양은 장면마다 다른 값을 가질 수 없어서, 이 장면 전용 복사본을 먼저 만든다. */
  const own = (s: Scene, obj: SceneObject) => (onlyHere(s, obj, open, all) ? { scene: s, id: obj.id } : forkIn(s, obj.id, open, t("vs.forkName", { name: obj.name, n: at + 1 })));
  const paint = (obj: SceneObject, patch: Partial<SceneObject["material"]>) => {
    let id = obj.id;
    edit((s) => {
      const next = own(s, obj);
      id = next.id;
      return updateObject(next.scene, id, { material: { ...findObject(next.scene, id)!.material, ...patch } });
    });
    select(id);
  };
  const shape = (obj: SceneObject) => {
    let id = obj.id;
    if (!onlyHere(scene, obj, open, all)) edit((s) => { const next = own(s, obj); id = next.id; return next.scene; });
    select(id);
    onShape();
  };
  return (
    <div className="flex flex-col text-[12px]">
      <div className="flex items-center gap-1 border-b border-line px-3 py-2">
        <Button variant="primary" onClick={() => go(null)}>← {t("vs.all")}</Button>
        <span className="num ml-auto text-[11px] text-muted">{at + 1} / {all.length}</span>
        <Button disabled={at <= 0} aria-label={t("sc.prev")} title={t("sc.prev")} onClick={() => go(all[at - 1])}>‹</Button>
        <Button disabled={at >= all.length - 1} aria-label={t("sc.next")} title={t("sc.next")} onClick={() => go(all[at + 1])}>›</Button>
        <Button title={t("shots.play")} onClick={() => setTimeline({ time: open.start, preview: true, playing: true })}>▶</Button>
      </div>
      {open.index >= 0 ? (
        <div key={open.start} className="flex flex-col gap-1 border-b border-line p-3">
          <TextInput aria-label={t("shots.title")} placeholder={t("shots.title")} defaultValue={open.title} maxLength={120}
            onBlur={(e) => { const v = e.target.value; if (v !== open.title) edit((s) => ({ ...s, animation: retitle(s.animation, open, { title: v }) })); }} />
          <TextInput aria-label={t("shots.subtitle")} placeholder={t("shots.subtitle")} defaultValue={open.subtitle} maxLength={240}
            onBlur={(e) => { const v = e.target.value; if (v !== open.subtitle) edit((s) => ({ ...s, animation: retitle(s.animation, open, { subtitle: v }) })); }} />
        </div>
      ) : null}
      <p className="px-3 pt-2 text-[11px] text-muted">{t("vs.objectsHelp")}</p>
      <ul className="flex flex-col gap-1.5 p-3">
        {here.map((o) => {
          const now = stateIn(scene, o, open), on = o.id === selectedId, mine = onlyHere(scene, o, open, all);
          return (
            <li key={o.id} className={`rounded border ${on ? "border-accent" : "border-line"}`}>
              <div className="flex items-center gap-1.5 px-2 py-1.5">
                <input type="checkbox" checked aria-label={t("vs.showHere", { name: o.name })} title={t("vs.showHere", { name: o.name })} onChange={() => change(o.id, { visible: false })} />
                <button type="button" aria-expanded={on} onClick={() => select(on ? null : o.id)} className="min-w-0 flex-1 truncate text-left font-medium hover:text-accent">{o.name}</button>
                {mine && all.length > 1 ? <Badge>{t("vs.mine")}</Badge> : null}
              </div>
              {on ? (
                <div className="flex flex-col gap-1.5 border-t border-line p-2">
                  <NumberField label={t("vs.size")} value={tidy(size(now.scale))} min={0.1} max={5} step={0.1} check={(v) => (v > 0 ? null : "inspector.invalidNumber")} onCommit={(scale) => change(o.id, { scale })} />
                  <NumberField label={t("vs.opacity")} value={Math.round(now.opacity * 100)} min={0} max={100} step={5} check={(v) => (v < 0 || v > 100 ? "inspector.invalidNumber" : null)} onCommit={(v) => change(o.id, { opacity: v / 100 })} />
                  {(["X", "Y", "Z"] as const).map((axis, i) => (
                    <NumberField key={axis} label={t("vs.place", { axis })} value={tidy(now.position[i])} min={-500} max={500} step={1} onCommit={(v) => change(o.id, { position: now.position.map((p, k) => (k === i ? v : p)) as Vec3 })} />
                  ))}
                  {o.type === "geometry" ? (
                    <div className="flex items-center gap-1.5 px-2">
                      <span className="min-w-0 flex-1 text-[11px] text-muted">{t(o.material.measured_metal ? "style.metal" : "vs.color")}</span>
                      {o.material.measured_metal ? (
                        <div className="w-32"><Select aria-label={t("style.metal")} value={o.material.measured_metal} onChange={(e) => paint(o, { measured_metal: e.target.value as MeasuredMetal })}>
                          {METALS.map((m) => <option key={m} value={m}>{t(`chiral.choice.material.${m}`)}</option>)}
                        </Select></div>
                      ) : <ColorBox key={o.material.base_color} value={o.material.base_color} label={t("vs.color")} onDone={(base_color) => paint(o, { base_color })} />}
                    </div>
                  ) : null}
                  <div className="px-2"><Button onClick={() => shape(o)}>{t("vs.shape")}</Button></div>
                  {mine ? null : <p className="px-2 text-[11px] text-muted">{t("vs.forkHelp")}</p>}
                </div>
              ) : null}
            </li>
          );
        })}
        {here.length ? null : <li className="text-muted">{t("vs.empty")}</li>}
      </ul>
      {rest.length ? (
        <div className="flex flex-col gap-1 border-t border-line p-3">
          <span className="text-[11px] text-muted">{t("vs.hidden")}</span>
          {rest.map((o) => (
            <label key={o.id} className="flex items-center gap-1.5 text-muted"><input type="checkbox" checked={false} onChange={() => { change(o.id, { visible: true }); select(o.id); }} />{o.name}</label>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** 색을 고르는 동안에는 바꾸지 않고, 다 고르면 한 번에(고를 때마다 실행 취소가 쌓이지 않게). */
function ColorBox({ value, label, onDone }: { value: string; label: string; onDone: (v: string) => void }) {
  const [now, setNow] = useState(value);
  return <input type="color" aria-label={label} value={now} className="h-6 w-10 cursor-pointer rounded border border-line bg-transparent" onChange={(e) => setNow(e.target.value)} onBlur={() => now !== value && onDone(now)} />;
}
