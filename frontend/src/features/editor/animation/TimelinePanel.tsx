"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Field, Notice, Select, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Animation, Capabilities, Dataset, Interpolation, Series } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { NumberField } from "../inspector/NumberField";
import { findObject } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { useViewport } from "../viewport/viewportStore";
import { dataStep, frameCount, snapTime } from "./evaluate";
import {
  addCameraKey,
  addGrowKey,
  addObjectKey,
  addRangeKey,
  lastKeyTime,
  objectKey,
  removeCameraKey,
  removeGrowKey,
  removeObjectKey,
  removeRangeKey,
  setParticles,
  stepCounts,
} from "./keys";
import { CaptionsSection } from "./CaptionsSection";
import { EffectsSection } from "./EffectsSection";
import { FinalCutSection } from "./FinalCutSection";
import { GenMediaSection } from "./GenMediaSection";
import { RenderDialog } from "./RenderDialog";

function KeyChips({ times, current, onJump, onRemove }: { times: number[]; current: number; onJump: (t: number) => void; onRemove: (t: number) => void }) {
  const { t } = useI18n();
  if (times.length === 0) return <span className="text-[11px] text-muted">{t("timeline.noKeys")}</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {times.map((time) => (
        <span key={time} className={`inline-flex items-center rounded border px-1 text-[11px] ${Math.abs(time - current) < 1e-6 ? "border-accent text-accent" : "border-line"}`}>
          <button type="button" className="num px-1" onClick={() => onJump(time)} title={t("timeline.jump")}>
            ◆ {formatNumber(time, 4)} s
          </button>
          <button type="button" className="px-0.5 text-muted hover:text-err" onClick={() => onRemove(time)} aria-label={t("common.delete")}>
            ✕
          </button>
        </span>
      ))}
    </div>
  );
}

/** 타임라인: 재생 · 길이 · FPS · 키프레임(카메라 · 물체 · 색 범위) · 데이터 시각 맞추기 · 입자 · 렌더. */
export function TimelinePanel({ projectId, datasets, series, capabilities, flush }: {
  projectId: number;
  datasets: Dataset[];
  series: Series[];
  capabilities: Capabilities | null;
  flush: () => Promise<boolean>;
}) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const edit = useEditor((s) => s.edit);
  const selectedId = useEditor((s) => s.selectedId);
  const timeline = useEditor((s) => s.timeline);
  const setTimeline = useEditor((s) => s.setTimeline);
  const colors = useViewport((s) => s.colors);
  const [loop, setLoop] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [growRadius, setGrowRadius] = useState(20);
  const anim = scene.animation;
  const selected = findObject(scene, selectedId) ?? null;
  const frames = frameCount(anim);
  const counts = useMemo(() => stepCounts(scene, datasets, series), [scene, datasets, series]);
  const setAnim = (change: (a: Animation) => Animation) => edit((s) => ({ ...s, animation: change(s.animation) }));
  const time = Math.min(timeline.time, anim.duration);
  const jump = (value: number) => setTimeline({ time: Math.min(Math.max(0, value), anim.duration), preview: true });

  const frameRef = useRef<number | null>(null);
  useEffect(() => {
    if (!timeline.playing) return;
    let last = performance.now();
    const tick = (now: number) => {
      const state = useEditor.getState();
      const duration = state.scene.animation.duration;
      let next = state.timeline.time + (now - last) / 1000;
      last = now;
      if (next >= duration) {
        if (loop) next %= duration;
        else {
          state.setTimeline({ time: duration, playing: false });
          return;
        }
      }
      state.setTimeline({ time: next });
      frameRef.current = requestAnimationFrame(tick);
    };
    frameRef.current = requestAnimationFrame(tick);
    return () => {
      if (frameRef.current) cancelAnimationFrame(frameRef.current);
    };
  }, [timeline.playing, loop]);
  useEffect(() => () => useEditor.getState().setTimeline({ playing: false }), []);

  const track = selected ? anim.tracks.find((tr) => tr.object_id === selected.id) : undefined;
  const particle = selected ? anim.particles.find((p) => p.object_id === selected.id) : undefined;
  const isStreamlines = selected?.analysis?.params.kind === "streamlines";
  const currentRange = selected?.data
    ? selected.data.range.mode === "custom" && selected.data.range.min !== null && selected.data.range.max !== null
      ? ([selected.data.range.min, selected.data.range.max] as const)
      : colors[selected.id]
        ? ([colors[selected.id].min, colors[selected.id].max] as const)
        : null
    : null;
  const stepped = scene.objects.filter((o) => (counts[o.id] ?? 1) > 1);

  return (
    <div className="flex flex-col gap-3 p-2 text-[12px]">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" onClick={() => setTimeline({ playing: !timeline.playing, preview: true, time: time >= anim.duration ? 0 : time })}>
          {timeline.playing ? `❚❚ ${t("timeline.pause")}` : `▶ ${t("timeline.play")}`}
        </Button>
        <Button onClick={() => setTimeline({ time: 0, playing: false })}>⏮ {t("timeline.start")}</Button>
        <Toggle label={t("timeline.loop")} checked={loop} onChange={setLoop} />
        <Toggle label={t("timeline.preview")} checked={timeline.preview} onChange={(preview) => setTimeline({ preview, playing: preview && timeline.playing })} />
        <span className="num text-muted">
          {t("timeline.position", { time: formatNumber(time, 4), duration: formatNumber(anim.duration, 4), frame: Math.min(frames, Math.floor(time * anim.fps + 1e-9) + 1), frames })}
        </span>
        <Button className="ml-auto" disabled={!capabilities?.render?.available} title={capabilities?.render?.available ? undefined : t("render.unavailable")} onClick={() => setRendering(true)}>
          {t("render.open")}
        </Button>
      </div>
      <input
        type="range"
        className="w-full"
        min={0}
        max={anim.duration}
        step={1 / anim.fps}
        value={time}
        aria-label={t("timeline.scrub")}
        onChange={(e) => jump(snapTime(Number(e.target.value), anim.fps))}
      />
      <p className="text-[11px] text-muted">{t("timeline.note")}</p>

      <div className="grid gap-x-4 gap-y-2 md:grid-cols-3">
        <section className="flex flex-col gap-1">
          <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("timeline.settings")}</h3>
          <NumberField
            label={t("timeline.duration")}
            value={anim.duration}
            min={0.5}
            max={120}
            step={0.5}
            check={(v) => (v <= 0 || v > 3600 ? "inspector.invalidNumber" : v < lastKeyTime(anim) ? "timeline.durationBeforeKeys" : null)}
            onCommit={(duration) => setAnim((a) => ({ ...a, duration }))}
          />
          <NumberField label={t("timeline.fps")} value={anim.fps} min={1} max={120} step={1} check={(v) => (!Number.isInteger(v) || v < 1 || v > 120 ? "inspector.invalidNumber" : null)} onCommit={(fps) => setAnim((a) => ({ ...a, fps }))} />
          <Field label={t("timeline.interpolation")}>
            <Select value={anim.interpolation} onChange={(e) => setAnim((a) => ({ ...a, interpolation: e.target.value as Interpolation }))}>
              <option value="smooth">{t("timeline.interp.smooth")}</option>
              <option value="linear">{t("timeline.interp.linear")}</option>
              <option value="spline">{t("timeline.interp.spline")}</option>
            </Select>
          </Field>
          <p className="text-[11px] text-muted">{t("timeline.interpNote")}</p>
        </section>

        <section className="flex flex-col gap-1">
          <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("timeline.camera")}</h3>
          <KeyChips times={anim.camera.map((k) => k.time)} current={time} onJump={jump} onRemove={(at) => setAnim((a) => removeCameraKey(a, at))} />
          <Button disabled={!scene.camera} onClick={() => scene.camera && setAnim((a) => addCameraKey(a, { time, ...scene.camera! }))}>
            {t("timeline.addCameraKey")}
          </Button>
          <p className="text-[11px] text-muted">{t("timeline.cameraHelp")}</p>
        </section>

        <section className="flex flex-col gap-1">
          <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("timeline.dataTime")}</h3>
          <Toggle label={t("timeline.syncData")} checked={anim.data_time.enabled} onChange={(enabled) => setAnim((a) => ({ ...a, data_time: { ...a.data_time, enabled } }))} />
          <NumberField
            label={t("timeline.stepsPerSecond")}
            value={anim.data_time.steps_per_second}
            min={0.1}
            max={30}
            step={0.1}
            check={(v) => (v <= 0 || v > 1000 ? "inspector.invalidNumber" : null)}
            onCommit={(steps_per_second) => setAnim((a) => ({ ...a, data_time: { ...a.data_time, steps_per_second } }))}
          />
          <NumberField
            label={t("timeline.startStep")}
            value={anim.data_time.start_step + 1}
            min={1}
            max={Math.max(2, ...Object.values(counts))}
            step={1}
            check={(v) => (!Number.isInteger(v) || v < 1 ? "inspector.invalidNumber" : null)}
            onCommit={(v) => setAnim((a) => ({ ...a, data_time: { ...a.data_time, start_step: v - 1 } }))}
          />
          <Toggle label={t("timeline.loopData")} checked={anim.data_time.loop} onChange={(loopData) => setAnim((a) => ({ ...a, data_time: { ...a.data_time, loop: loopData } }))} />
          {stepped.length === 0 ? <p className="text-[11px] text-muted">{t("timeline.noSteps")}</p> : null}
          {stepped.map((o) => {
            const count = counts[o.id];
            const step = dataStep(anim.data_time, time, count, o.data!.time_index);
            const value = o.data!.series_id
              ? series.find((s) => s.id === o.data!.series_id)?.times[step]
              : datasets.find((d) => d.id === o.data!.dataset_id)?.display?.time_steps?.values[step];
            return (
              <div key={o.id} className="num text-[11px]">
                {o.name}: {t("timeline.stepShown", { step: step + 1, count, value: value === null || value === undefined ? "—" : formatNumber(value, 6) })}
              </div>
            );
          })}
          <p className="text-[11px] text-muted">{t("timeline.dataNote")}</p>
        </section>
      </div>

      <section className="flex flex-col gap-1">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("timeline.object")}</h3>
        {!selected || selected.type === "light" ? (
          <p className="text-[11px] text-muted">{t("timeline.selectObject")}</p>
        ) : (
          <div className="grid gap-x-4 gap-y-2 md:grid-cols-3">
            <div className="flex flex-col gap-1">
              <div className="font-medium">
                {selected.name} · {t("timeline.transformKeys")}
              </div>
              <KeyChips times={(track?.transform ?? []).map((k) => k.time)} current={time} onJump={jump} onRemove={(at) => setAnim((a) => removeObjectKey(a, selected.id, at))} />
              <Button onClick={() => setAnim((a) => addObjectKey(a, selected.id, objectKey(selected, time)))}>{t("timeline.addObjectKey")}</Button>
              <p className="text-[11px] text-muted">{t("timeline.objectHelp")}</p>
            </div>
            {selected.type === "geometry" ? (
              <div className="flex flex-col gap-1">
                <div className="font-medium">{t("timeline.growKeys")}</div>
                <KeyChips times={(track?.grow ?? []).map((k) => k.time)} current={time} onJump={jump} onRemove={(at) => setAnim((a) => removeGrowKey(a, selected.id, at))} />
                <NumberField label={t("timeline.growRadius")} value={growRadius} min={0} max={100000} step={1} check={(v) => (v < 0 ? "inspector.invalidNumber" : null)} onCommit={setGrowRadius} />
                <Button onClick={() => setAnim((a) => addGrowKey(a, selected.id, { time, radius: growRadius }))}>{t("timeline.addGrowKey", { radius: formatNumber(growRadius, 4) })}</Button>
                <p className="text-[11px] text-muted">{t("timeline.growHelp")}</p>
              </div>
            ) : null}
            {selected.data ? (
              <div className="flex flex-col gap-1">
                <div className="font-medium">{t("timeline.rangeKeys")}</div>
                <KeyChips times={(track?.color_range ?? []).map((k) => k.time)} current={time} onJump={jump} onRemove={(at) => setAnim((a) => removeRangeKey(a, selected.id, at))} />
                <Button disabled={!currentRange} onClick={() => currentRange && setAnim((a) => addRangeKey(a, selected.id, { time, min: currentRange[0], max: currentRange[1] }))}>
                  {t("timeline.addRangeKey", { min: currentRange ? formatNumber(currentRange[0], 4) : "—", max: currentRange ? formatNumber(currentRange[1], 4) : "—" })}
                </Button>
                <p className="text-[11px] text-muted">{t("timeline.rangeHelp")}</p>
              </div>
            ) : null}
            {isStreamlines ? (
              <div className="flex flex-col gap-1">
                <Toggle
                  label={t("timeline.particles")}
                  checked={Boolean(particle)}
                  onChange={(on) => setAnim((a) => setParticles(a, selected.id, on ? { object_id: selected.id, per_line: 5, time_scale: 1, size: 1 } : null))}
                />
                {particle ? (
                  <>
                    <NumberField label={t("timeline.perLine")} value={particle.per_line} min={1} max={50} step={1} check={(v) => (!Number.isInteger(v) || v < 1 || v > 50 ? "inspector.invalidNumber" : null)} onCommit={(per_line) => setAnim((a) => setParticles(a, selected.id, { ...particle, per_line }))} />
                    <NumberField label={t("timeline.timeScale")} value={particle.time_scale} min={0.01} max={10} step={0.01} check={(v) => (v <= 0 ? "inspector.invalidNumber" : null)} onCommit={(time_scale) => setAnim((a) => setParticles(a, selected.id, { ...particle, time_scale }))} />
                    <NumberField label={t("timeline.particleSize")} value={particle.size} min={0.2} max={5} step={0.1} check={(v) => (v <= 0 ? "inspector.invalidNumber" : null)} onCommit={(size) => setAnim((a) => setParticles(a, selected.id, { ...particle, size }))} />
                  </>
                ) : null}
                <p className="text-[11px] text-muted">{t("timeline.particlesHelp")}</p>
              </div>
            ) : null}
          </div>
        )}
      </section>

      <CaptionsSection anim={anim} time={time} setAnim={setAnim} onJump={jump} />

      <EffectsSection anim={anim} setAnim={setAnim} />

      <FinalCutSection projectId={projectId} />

      <GenMediaSection projectId={projectId} />

      {anim.tracks.length ? (
        <section className="flex flex-wrap items-center gap-1">
          <span className="text-[11px] text-muted">{t("timeline.animated")}</span>
          {anim.tracks.map((tr) => {
            const obj = findObject(scene, tr.object_id);
            return obj ? (
              <button key={tr.object_id} type="button" onClick={() => useEditor.getState().select(obj.id)}>
                <Badge tone={obj.id === selectedId ? "accent" : "muted"}>
                  {obj.name} · {tr.transform.length + tr.color_range.length}
                </Badge>
              </button>
            ) : null;
          })}
        </section>
      ) : null}

      {timeline.preview ? <Notice tone="info">{t("timeline.previewNote")}</Notice> : null}
      {rendering ? <RenderDialog projectId={projectId} time={time} flush={flush} onClose={() => setRendering(false)} /> : null}
    </div>
  );
}

