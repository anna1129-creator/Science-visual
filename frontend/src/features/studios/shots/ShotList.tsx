"use client";

import { useState } from "react";
import { Button, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Animation } from "@/lib/api/types";
import { RenderDialog } from "@/features/editor/animation/RenderDialog";
import { useEditor } from "@/features/editor/state/store";
import { sphereOfBounds } from "@/features/editor/viewport/cameraViews";
import { useViewport } from "@/features/editor/viewport/viewportStore";
import { applyShots, CAMERA_MOVES, newShot, shotsFromCaptions, type CameraMove, type ShotPlan } from "./shotCamera";

/**
 * 장면 목록(영상 편집): 장면마다 제목 · 둘째 줄 · 길이 · 카메라 움직임 · 볼 물체 · 자막을 고르면
 * 카메라 키 · 자막 · 장면 전환 · 영상 길이를 바로 만들어 준다(모양 값 · 물체 키는 그대로). ▶ 로 그 장면부터 미리 보기.
 */
export function ShotList({ projectId, flush }: { projectId: number; flush: () => Promise<boolean> }) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const edit = useEditor((s) => s.edit);
  const selectedId = useEditor((s) => s.selectedId);
  const setTimeline = useEditor((s) => s.setTimeline);
  const time = useEditor((s) => s.timeline.time);
  const bounds = useViewport((s) => s.bounds);
  const [rendering, setRendering] = useState(false);
  const anim = scene.animation;
  const shots = (anim.shots ?? []) as ShotPlan[];
  const objects = scene.objects.filter((o) => o.type !== "light" && o.type !== "group");
  const whole = bounds ? sphereOfBounds(bounds) : { center: [0, 0, 0] as [number, number, number], radius: 10 };
  const hasTracks = anim.tracks.some((tr) => tr.transform.length || tr.color_range.length || (tr.grow ?? []).length);

  const save = (next: ShotPlan[]) =>
    edit((s) => ({ ...s, animation: next.length ? applyShots(s.animation as Animation, next, s, whole) : { ...s.animation, shots: [] } }));
  const change = (i: number, patch: Partial<ShotPlan>) => save(shots.map((s, k) => (k === i ? { ...s, ...patch } : s)));
  const move = (i: number, by: number) => {
    const list = [...shots];
    const [item] = list.splice(i, 1);
    list.splice(Math.max(0, Math.min(list.length, i + by)), 0, item);
    save(list);
  };
  const startOf = (i: number) => shots.slice(0, i).reduce((sum, s) => sum + s.duration, 0);
  const total = shots.reduce((sum, s) => sum + s.duration, 0);
  const view = () => (scene.camera ? { position: scene.camera.position, target: scene.camera.target, fov: scene.camera.fov } : null);

  return (
    <div className="flex h-full flex-col gap-1 overflow-auto p-2 text-[12px]">
      <div className="flex flex-wrap items-center gap-1">
        <Button variant="primary" onClick={() => save([...shots, newShot(selectedId ?? objects[0]?.id ?? null, t("shots.newTitle", { n: shots.length + 1 }), shots.length)])}>
          {t("shots.add")}
        </Button>
        {!shots.length && (anim.captions ?? []).length ? (
          <Button onClick={() => save(shotsFromCaptions(anim as Animation, scene.objects))}>{t("shots.fromStoryboard")}</Button>
        ) : null}
        <span className="num text-muted">{t("shots.total", { count: shots.length, seconds: total.toFixed(1) })}</span>
        <Button className="ml-auto" disabled={!shots.length} onClick={() => setRendering(true)}>{t("render.open")}</Button>
      </div>
      <p className="text-[11px] text-muted">{shots.length ? t("shots.note") : t("shots.empty")}</p>
      {shots.length && hasTracks ? <Notice tone="warning">{t("shots.tracksWarn")}</Notice> : null}
      {shots.map((s, i) => (
        <div key={s.id} className={`grid grid-cols-[auto_minmax(0,2fr)_minmax(0,2fr)_70px_minmax(0,1.4fr)_minmax(0,1.2fr)_auto] items-center gap-1 rounded border p-1 ${time >= startOf(i) && time < startOf(i) + s.duration ? "border-accent" : "border-line"}`}>
          <button type="button" title={t("shots.play")} className="rounded px-1 text-accent hover:bg-panel-2" onClick={() => setTimeline({ time: startOf(i), preview: true, playing: true })}>
            ▶ <span className="num">{i + 1}</span>
          </button>
          <TextInput aria-label={t("shots.title")} placeholder={t("shots.title")} value={s.title} maxLength={120} onChange={(e) => change(i, { title: e.target.value })} />
          <TextInput aria-label={t("shots.subtitle")} placeholder={t("shots.subtitle")} value={s.subtitle} maxLength={240} onChange={(e) => change(i, { subtitle: e.target.value })} />
          <TextInput aria-label={t("shots.seconds")} type="number" min={0.5} max={120} step={0.5} defaultValue={s.duration} className="num"
            onBlur={(e) => { const v = Number(e.target.value); if (v >= 0.5 && v <= 120) change(i, { duration: v }); }} />
          <Select aria-label={t("shots.move")} value={s.move} onChange={(e) => change(i, { move: e.target.value as CameraMove })}>
            {CAMERA_MOVES.map((m) => <option key={m} value={m}>{t(`shots.move.${m}`)}</option>)}
          </Select>
          <Select aria-label={t("shots.target")} value={s.target ?? ""} onChange={(e) => change(i, { target: e.target.value || null })}>
            <option value="">{t("shots.whole")}</option>
            {objects.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </Select>
          <div className="flex items-center gap-0.5">
            {s.move === "manual" ? (
              <>
                <Button title={t("shots.saveStartHint")} onClick={() => { const v = view(); if (v) change(i, { start_view: v }); }}>{s.start_view ? "✓ " : ""}{t("shots.saveStart")}</Button>
                <Button title={t("shots.saveEndHint")} onClick={() => { const v = view(); if (v) change(i, { end_view: v }); }}>{s.end_view ? "✓ " : ""}{t("shots.saveEnd")}</Button>
              </>
            ) : null}
            <input type="checkbox" title={t("shots.caption")} aria-label={t("shots.caption")} checked={s.caption} onChange={(e) => change(i, { caption: e.target.checked })} />
            <Button variant="ghost" disabled={i === 0} onClick={() => move(i, -1)} aria-label="up">↑</Button>
            <Button variant="ghost" disabled={i === shots.length - 1} onClick={() => move(i, 1)} aria-label="down">↓</Button>
            <Button variant="ghost" onClick={() => save(shots.filter((_, k) => k !== i))} aria-label={t("timeline.captionRemove")}>✕</Button>
          </div>
        </div>
      ))}
      {rendering ? <RenderDialog projectId={projectId} time={time} flush={flush} onClose={() => setRendering(false)} /> : null}
    </div>
  );
}
