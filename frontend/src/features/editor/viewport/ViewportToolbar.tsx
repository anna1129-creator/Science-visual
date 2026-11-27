"use client";

import { useEffect } from "react";
import { Button, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Axis } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { useEditor, type GizmoMode } from "../state/store";
import { axisRange, VIEW_PRESETS } from "./cameraViews";
import { useViewport } from "./viewportStore";
import { useDraw } from "@/features/studios/shots/drawStore";

const MODES: [GizmoMode, MessageKey, string][] = [
  ["translate", "viewport.move", "w"],
  ["rotate", "viewport.rotate", "e"],
  ["scale", "viewport.scale", "r"],
];

/** 뷰포트 위 막대: 손잡이 · 보기 방향 · 맞춤 · 그리드 · 축 · 단면 · 배경 · 스크린샷. */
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

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "SELECT" || target.tagName === "TEXTAREA")) return;
      const mode = MODES.find(([, , key]) => key === e.key.toLowerCase());
      if (mode && !e.ctrlKey && !e.metaKey) setGizmo(mode[0]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setGizmo]);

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

  return (
    <div className="flex flex-wrap items-center gap-1 border-b border-line bg-panel px-2 py-1">
      <div className="flex gap-1" role="group" aria-label={t("viewport.transformHint")} title={t("viewport.transformHint")}>
        {MODES.map(([mode, label]) => (
          <Button key={mode} active={gizmo === mode} onClick={() => setGizmo(mode)}>
            {t(label)}
          </Button>
        ))}
      </div>
      <span className="mx-1 h-5 w-px bg-line" />
      <div className="flex gap-1" role="group" aria-label={t("viewport.camera")}>
        {VIEW_PRESETS.map((preset) => (
          <Button key={preset} onClick={() => send({ kind: "preset", preset })}>
            {t(`viewport.${preset}` as MessageKey)}
          </Button>
        ))}
        <Button onClick={() => send({ kind: "fit" })}>{t("viewport.fit")}</Button>
      </div>
      <span className="mx-1 h-5 w-px bg-line" />
      <Button active={drawing} title={t("draw.hint")} onClick={() => setDrawing(!drawing)}>
        ✎ {t("draw.toggle")}
      </Button>
      <Button active={view.grid} onClick={() => setView({ grid: !view.grid })}>
        {t("viewport.grid")}
      </Button>
      <Button active={view.axes} onClick={() => setView({ axes: !view.axes })}>
        {t("viewport.axes")}
      </Button>
      <Button active={wireframeAll} onClick={() => setWireframeAll(!wireframeAll)}>
        {t("viewport.wireframe")}
      </Button>
      <label className="flex items-center gap-1 text-[11px] text-muted">
        {t("viewport.upAxis")}
        <Select className="w-12" value={view.up_axis} onChange={(e) => setView({ up_axis: e.target.value as "y" | "z" })}>
          <option value="y">Y</option>
          <option value="z">Z</option>
        </Select>
      </label>
      <label className="flex items-center gap-1 text-[11px] text-muted">
        {t("viewport.background")}
        <input type="color" className="h-6 w-7" value={view.background} onChange={(e) => setView({ background: e.target.value })} />
      </label>
      <span className="mx-1 h-5 w-px bg-line" />
      <Button active={section.enabled} onClick={() => setSection({ enabled: !section.enabled, position: section.enabled ? section.position : (low + high) / 2 })}>
        {t("viewport.section")}
      </Button>
      {section.enabled ? (
        <div className="flex items-center gap-1" title={t("viewport.sectionNote")}>
          <Select aria-label={t("viewport.sectionAxis")} className="w-12" value={section.axis} onChange={(e) => setSection({ axis: e.target.value as Axis })}>
            <option value="x">X</option>
            <option value="y">Y</option>
            <option value="z">Z</option>
          </Select>
          <input
            type="range"
            aria-label={t("viewport.sectionPosition")}
            min={low}
            max={high}
            step={(high - low) / 200 || 0.01}
            value={Math.min(high, Math.max(low, section.position))}
            onChange={(e) => setSection({ position: Number(e.target.value) })}
          />
          <span className="num w-16 text-[11px] text-muted">{formatNumber(section.position, 4)}</span>
          <Button active={section.flip} onClick={() => setSection({ flip: !section.flip })}>
            {t("viewport.sectionFlip")}
          </Button>
        </div>
      ) : null}
      <Button className="ml-auto" onClick={screenshot} disabled={!capture}>
        {t("viewport.screenshot")}
      </Button>
    </div>
  );
}
