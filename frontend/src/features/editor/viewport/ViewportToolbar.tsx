"use client";

import { useEffect, useState } from "react";
import { Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Axis } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { useEditor, type GizmoMode } from "../state/store";
import { axisRange, VIEW_PRESETS } from "./cameraViews";
import { useViewport } from "./viewportStore";
import { useDraw } from "@/features/studios/shots/drawStore";
import { IconButton, type EditorIconName } from "../EditorIcon";
import { useRecorder } from "../animation/recorder";
import { MAX_SECONDS, mergeRecording, toKeys } from "../animation/recording";
import { sphereOfBounds } from "./cameraViews";

const MODES: [GizmoMode, MessageKey, string][] = [
  ["translate", "viewport.move", "w"],
  ["rotate", "viewport.rotate", "e"],
  ["scale", "viewport.scale", "r"],
];
const ICON: Record<GizmoMode, EditorIconName> = { translate: "move", rotate: "rotate", scale: "scale" };

/** 뷰포트 위 막대(아이콘 한 줄): 손잡이 · 보기 방향 · 맞춤 · 그리기 · 그리드 · 축 · 단면 · 배경 · 스크린샷. 이름은 마우스를 올리면. */
export function ViewportToolbar() {
  const { t } = useI18n();
  const gizmo = useEditor((s) => s.gizmo);
  const setGizmo = useEditor((s) => s.setGizmo);
  const send = useEditor((s) => s.send);
  const edit = useEditor((s) => s.edit);
  const view = useEditor((s) => s.scene.view);
  const section = useEditor((s) => s.scene.section);
  const wireframeAll = useEditor((s) => s.wireframeAll);
  const drawing = useDraw((s) => s.drawing);
  const setDrawing = useDraw((s) => s.setDrawing);
  const setWireframeAll = useEditor((s) => s.setWireframeAll);
  const projectName = useEditor((s) => s.projectName);
  const bounds = useViewport((s) => s.bounds);
  const capture = useViewport((s) => s.capture);
  const [low, high] = axisRange(bounds, section.axis);
  const recording = useRecorder((s) => s.recording);
  const [elapsed, setElapsed] = useState(0);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    if (!recording) return;
    const timer = window.setInterval(() => setElapsed((performance.now() - useRecorder.getState().startedAt) / 1000), 200);
    return () => window.clearInterval(timer);
  }, [recording]);
  useEffect(() => {
    // 최대 길이에서 저절로 멈춘 녹화도 타임라인에 넣는다
    if (!recording && elapsed > 0) finishRecording();
  }, [recording]); // eslint-disable-line react-hooks/exhaustive-deps

  /** 녹화: 타임라인의 지금 시각부터, 화면을 돌리거나 물체를 손잡이로 옮기는 대로 기록 → 멈추면 키프레임으로 줄여 타임라인에. */
  const startRecording = () => {
    const state = useEditor.getState();
    state.setTimeline({ preview: false, playing: false });
    setNote(null);
    setElapsed(0.001);
    useRecorder.getState().start(state.timeline.time);
  };
  const finishRecording = () => {
    const { t0, stop, take } = useRecorder.getState();
    stop();
    const samples = take();
    setElapsed(0);
    const scene = useEditor.getState().scene;
    const size = bounds ? sphereOfBounds(bounds).radius : 1;
    const rec = toKeys(samples, t0, size, scene);
    if (!rec.camera.length && !rec.tracks.length) {
      setNote(t("record.nothing"));
      return;
    }
    edit((s) => mergeRecording(s, rec, t0));
    setNote(t("record.done", { camera: rec.camera.length, objects: rec.tracks.length, from: t0.toFixed(1), to: (t0 + rec.seconds).toFixed(1) }));
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "SELECT" || target.tagName === "TEXTAREA")) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const mode = MODES.find(([, , key]) => key === e.key.toLowerCase());
      if (mode) setGizmo(mode[0]);
      else if (e.key.toLowerCase() === "f") send({ kind: "fit" });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setGizmo, send]);

  const setView = (patch: Partial<typeof view>) => edit((s) => ({ ...s, view: { ...s.view, ...patch } }));
  const setSection = (patch: Partial<typeof section>) => edit((s) => ({ ...s, section: { ...s.section, ...patch } }));

  const screenshot = () => {
    if (!capture) return;
    const link = document.createElement("a");
    const stamp = new Date().toISOString().replace(/[:.]/g, "-");
    link.download = `${projectName.replace(/[^\w.-]+/g, "_") || "scene"}-${stamp}.png`;
    link.href = capture();
    link.click();
  };

  const tip = (key: MessageKey, shortcut?: string) => `${t(key)}${shortcut ? ` (${shortcut})` : ""}`;
  return (
    <div className="flex h-9 shrink-0 items-center gap-0.5 overflow-x-auto border-b border-line bg-panel px-1.5 [scrollbar-width:none]">
      <div className="flex gap-0.5" role="group" aria-label={t("viewport.transformHint")}>
        {MODES.map(([mode, label, key]) => (
          <IconButton key={mode} icon={ICON[mode]} label={tip(label, key.toUpperCase())} active={gizmo === mode} onClick={() => setGizmo(mode)} />
        ))}
      </div>
      <span className="mx-1 h-5 w-px shrink-0 bg-line" />
      <span className="w-24 shrink-0">
      <Select aria-label={t("viewport.camera")} title={t("viewport.camera")} value=""
        onChange={(e) => e.target.value && send({ kind: "preset", preset: e.target.value as (typeof VIEW_PRESETS)[number] })}>
        <option value="">{t("viewport.camera")}</option>
        {VIEW_PRESETS.map((preset) => (
          <option key={preset} value={preset}>{t(`viewport.${preset}` as MessageKey)}</option>
        ))}
      </Select>
      </span>
      <IconButton icon="fit" label={tip("viewport.fit", "F")} onClick={() => send({ kind: "fit" })} />
      <span className="mx-1 h-5 w-px shrink-0 bg-line" />
      <IconButton icon="draw" label={`${t("draw.toggle")}
${t("draw.hint")}`} active={drawing} onClick={() => setDrawing(!drawing)} />
      <IconButton icon="grid" label={t("viewport.grid")} active={view.grid} onClick={() => setView({ grid: !view.grid })} />
      <IconButton icon="axes" label={t("viewport.axes")} active={view.axes} onClick={() => setView({ axes: !view.axes })} />
      <IconButton icon="wireframe" label={t("viewport.wireframe")} active={wireframeAll} onClick={() => setWireframeAll(!wireframeAll)} />
      <label className="ml-1 flex shrink-0 items-center gap-1 text-[11px] text-muted" title={t("viewport.upAxis")}>
        <span className="sr-only">{t("viewport.upAxis")}</span>↑
        <span className="w-11"><Select aria-label={t("viewport.upAxis")} value={view.up_axis} onChange={(e) => setView({ up_axis: e.target.value as "y" | "z" })}>
          <option value="y">Y</option>
          <option value="z">Z</option>
        </Select></span>
      </label>
      <label className="relative ml-1 flex h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded hover:bg-panel-2" title={t("viewport.background")}>
        <span className="h-4 w-4 rounded-sm border border-line" style={{ background: view.background }} />
        <input type="color" aria-label={t("viewport.background")} className="absolute inset-0 cursor-pointer opacity-0" value={view.background} onChange={(e) => setView({ background: e.target.value })} />
      </label>
      <span className="mx-1 h-5 w-px shrink-0 bg-line" />
      <IconButton icon="section" label={`${t("viewport.section")}
${t("viewport.sectionNote")}`} active={section.enabled}
        onClick={() => setSection({ enabled: !section.enabled, position: section.enabled ? section.position : (low + high) / 2 })} />
      {section.enabled ? (
        <div className="flex shrink-0 items-center gap-1" title={t("viewport.sectionNote")}>
          <span className="w-11"><Select aria-label={t("viewport.sectionAxis")} value={section.axis} onChange={(e) => setSection({ axis: e.target.value as Axis })}>
            <option value="x">X</option>
            <option value="y">Y</option>
            <option value="z">Z</option>
          </Select></span>
          <input
            type="range"
            className="w-28"
            aria-label={t("viewport.sectionPosition")}
            min={low}
            max={high}
            step={(high - low) / 200 || 0.01}
            value={Math.min(high, Math.max(low, section.position))}
            onChange={(e) => setSection({ position: Number(e.target.value) })}
          />
          <span className="num w-14 text-[11px] text-muted">{formatNumber(section.position, 4)}</span>
          <IconButton icon="flip" label={t("viewport.sectionFlip")} active={section.flip} onClick={() => setSection({ flip: !section.flip })} />
        </div>
      ) : null}
      <span className="mx-1 h-5 w-px shrink-0 bg-line" />
      <IconButton icon={recording ? "stop" : "record"} label={`${t(recording ? "record.stop" : "record.start")}
${t("record.hint", { max: MAX_SECONDS })}`}
        className={recording ? "ring-1 ring-err [&_svg]:text-err" : "[&_svg]:text-err/80"} onClick={() => (recording ? finishRecording() : startRecording())} />
      {recording ? <span className="num shrink-0 text-[11px] text-err">● {elapsed.toFixed(1)}s</span> : null}
      {note && !recording ? <span className="shrink-0 truncate text-[11px] text-muted" title={note}>{note}</span> : null}
      <IconButton className="ml-auto" icon="camera" label={t("viewport.screenshot")} onClick={screenshot} disabled={!capture} />
    </div>
  );
}
