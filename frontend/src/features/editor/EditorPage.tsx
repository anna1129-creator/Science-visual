"use client";

import { useCallback, useEffect, useState } from "react";
import { Button, Notice, Panel } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { projects, system } from "@/lib/api/endpoints";
import type { Capabilities, Dataset, Vec3 } from "@/lib/api/types";
import { TimelinePanel } from "./animation/TimelinePanel";
import { useShownScene } from "./animation/useShownScene";
import { AssistantPanel } from "./assistant/AssistantPanel";
import { DataPanel } from "./data/DataPanel";
import { GraphEditor } from "./graph/GraphEditor";
import { HistoryPanel } from "./history/HistoryPanel";
import { PresetsPanel } from "./presets/PresetsPanel";
import { PublicationPanel } from "./publication/PublicationPanel";
import { SceneHierarchy } from "./hierarchy/SceneHierarchy";
import { Inspector } from "./inspector/Inspector";
import { JobPanel } from "./jobs/JobPanel";
import { SaveStatus } from "./SaveStatus";
import { datasetObject } from "./state/defaults";
import { addObject, usesDataset } from "./state/sceneOps";
import { useEditor } from "./state/store";
import { useAutosave } from "./state/useAutosave";
import { useProjectData } from "./state/useProjectData";
import { CaptionOverlay } from "./animation/CaptionsSection";
import { VersionPanel } from "./versions/VersionPanel";
import { ColorBar } from "./viewport/ColorBar";
import { Viewport } from "./viewport/Viewport";
import { ViewportStatus } from "./viewport/ViewportStatus";
import { ViewportToolbar } from "./viewport/ViewportToolbar";

const LAST_PROJECT = "svs.lastProject";

function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: [T, string][] }) {
  return (
    <div className="flex gap-1" role="tablist">
      {items.map(([key, label]) => (
        <button
          key={key}
          role="tab"
          aria-selected={value === key}
          onClick={() => onChange(key)}
          className={`rounded px-2 py-0.5 text-[11px] font-semibold tracking-wide uppercase ${value === key ? "bg-accent/15 text-ink" : "text-muted hover:text-ink"}`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/** 메인 3D 편집기: 왼쪽 계층 · 데이터, 가운데 뷰포트, 오른쪽 속성 · 버전, 아래 작업. */
export function EditorPage({ projectId }: { projectId: number }) {
  const { t, tError } = useI18n();
  const load = useEditor((s) => s.load);
  const loadedId = useEditor((s) => s.projectId);
  const projectName = useEditor((s) => s.projectName);
  const scene = useEditor((s) => s.scene);
  const selectedId = useEditor((s) => s.selectedId);
  const edit = useEditor((s) => s.edit);
  const save = useAutosave();
  const [loadError, setLoadError] = useState<unknown>(null);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [left, setLeft] = useState<"scene" | "data">("scene");
  const [right, setRight] = useState<"inspector" | "assistant" | "presets" | "versions" | "publication">("inspector");
  const [bottom, setBottom] = useState<"jobs" | "nodes" | "history" | "timeline">("jobs");
  const timeline = useEditor((s) => s.timeline);
  const setTimeline = useEditor((s) => s.setTimeline);

  useEffect(() => {
    const panel = new URLSearchParams(window.location.search).get("panel");
    if (panel === "timeline") setBottom("timeline");
    if (panel === "publication") setRight("publication");
  }, []);
  const undo = useEditor((s) => s.undo);
  const redo = useEditor((s) => s.redo);
  const canUndo = useEditor((s) => s.past.length > 0);
  const canRedo = useEditor((s) => s.future.length > 0);
  const preview = useEditor((s) => s.preview);
  const setPreview = useEditor((s) => s.setPreview);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable)) return;
      if (!(e.ctrlKey || e.metaKey)) return;
      const key = e.key.toLowerCase();
      if (key === "z" && !e.shiftKey) {
        e.preventDefault();
        undo();
      } else if ((key === "z" && e.shiftKey) || key === "y") {
        e.preventDefault();
        redo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo, redo]);

  const autoAdd = useCallback(
    (dataset: Dataset, position: Vec3 | null) => {
      if (!dataset.display || dataset.display.kind === "none") return;
      if (usesDataset(useEditor.getState().scene, dataset.id)) return;
      const obj = datasetObject(dataset);
      if (position) obj.transform = { ...obj.transform, position };
      edit((s) => addObject(s, obj));
      useEditor.getState().send({ kind: "fit" });
    },
    [edit],
  );
  const data = useProjectData(loadedId === projectId ? projectId : null, autoAdd);
  const shown = useShownScene(data.datasets, data.series);

  const open = useCallback(async () => {
    setLoadError(null);
    try {
      load(await projects.get(projectId));
      try {
        window.localStorage.setItem(LAST_PROJECT, String(projectId));
      } catch {
        /* 기억 못 해도 편집은 된다 */
      }
    } catch (e) {
      setLoadError(e);
    }
  }, [projectId, load]);

  useEffect(() => {
    void open();
    system.capabilities().then(setCapabilities, () => setCapabilities(null));
  }, [open]);

  if (loadError) {
    return (
      <div className="p-4">
        <Notice tone="error">
          {t("editor.loadFailed")} {tError(loadError)}
        </Notice>
      </div>
    );
  }
  if (loadedId !== projectId) return <p className="p-4 text-muted">{t("common.loading")}</p>;

  return (
    <div
      className={`grid h-full min-h-[640px] grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)_340px] ${
        bottom === "nodes" || bottom === "timeline"
          ? "grid-rows-[auto_minmax(320px,1fr)_auto_auto_420px] lg:grid-rows-[auto_minmax(0,1fr)_minmax(300px,45%)]"
          : "grid-rows-[auto_minmax(360px,1fr)_auto_auto_200px] lg:grid-rows-[auto_minmax(0,1fr)_200px]"
      }`}
    >
      <div className="flex h-9 items-center gap-2 border-b border-line bg-panel px-3 lg:col-span-3">
        <h1 className="truncate text-[13px] font-semibold">{projectName}</h1>
        <Button variant="ghost" disabled={!canUndo} onClick={undo} title={`${t("history.undo")} (Ctrl+Z)`} aria-label={t("history.undo")}>
          ↶
        </Button>
        <Button variant="ghost" disabled={!canRedo} onClick={redo} title={`${t("history.redo")} (Ctrl+Shift+Z)`} aria-label={t("history.redo")}>
          ↷
        </Button>
        <div className="ml-auto">
          <SaveStatus save={save} reload={() => void open()} />
        </div>
      </div>

      <Panel
        className="order-3 border-r lg:order-none lg:row-span-1"
        title={
          <Tabs
            value={left}
            onChange={setLeft}
            items={[
              ["scene", t("editor.hierarchy")],
              ["data", t("editor.data")],
            ]}
          />
        }
      >
        {left === "scene" ? (
          <SceneHierarchy />
        ) : (
          <DataPanel projectId={projectId} datasets={data.datasets} series={data.series} capabilities={capabilities} refresh={data.refresh} addWhenReady={data.addWhenReady} />
        )}
      </Panel>

      <div className="order-2 flex min-h-0 flex-col lg:order-none">
        <ViewportToolbar />
        <div className="relative min-h-0 flex-1">
          <Viewport datasets={data.datasets} series={data.series} />
          <ColorBar scene={shown.scene} selectedId={selectedId} datasets={data.datasets} series={data.series} />
          <ViewportStatus scene={shown.scene} datasets={data.datasets} />
          {shown.animated ? <CaptionOverlay captions={shown.scene.animation.captions} time={timeline.time} /> : null}
          {shown.animated ? (
            <div className="absolute top-2 left-1/2 flex -translate-x-1/2 items-center gap-2 rounded border border-accent bg-panel/95 px-3 py-1 text-[12px]">
              <span className="num text-accent">{t("timeline.previewing", { time: timeline.time.toFixed(3) })}</span>
              <Button onClick={() => setTimeline({ preview: false, playing: false })}>{t("timeline.stopPreview")}</Button>
            </div>
          ) : null}
          {preview ? (
            <div className="absolute top-2 left-1/2 flex -translate-x-1/2 items-center gap-2 rounded border border-warn bg-panel/95 px-3 py-1 text-[12px]">
              <span className="text-warn">{t("history.previewing", { label: preview.label })}</span>
              <Button onClick={() => setPreview(null)}>{t("history.backToNow")}</Button>
            </div>
          ) : null}
        </div>
      </div>

      <Panel
        className="order-4 border-l lg:order-none"
        title={
          <Tabs
            value={right}
            onChange={setRight}
            items={[
              ["inspector", t("editor.inspector")],
              ["assistant", t("editor.assistant")],
              ["presets", t("editor.presets")],
              ["versions", t("editor.versions")],
              ["publication", t("editor.publication")],
            ]}
          />
        }
      >
        {right === "inspector" ? <Inspector datasets={data.datasets} series={data.series} onDatasetCreated={(id, position) => { data.addWhenReady(id, position); void data.refresh(); }} /> : null}
        {right === "assistant" ? <AssistantPanel projectId={projectId} datasets={data.datasets} /> : null}
        {right === "presets" ? <PresetsPanel datasets={data.datasets} /> : null}
        {right === "versions" ? <VersionPanel projectId={projectId} flush={save} /> : null}
        {right === "publication" ? <PublicationPanel /> : null}
      </Panel>

      <Panel
        className="order-5 border-t lg:order-none lg:col-span-3"
        title={
          <Tabs
            value={bottom}
            onChange={setBottom}
            items={[
              ["jobs", t("editor.jobs")],
              ["nodes", t("editor.nodes")],
              ["history", t("editor.history")],
              ["timeline", t("editor.timeline")],
            ]}
          />
        }
      >
        {bottom === "jobs" ? (
          <>
            {data.error ? <p className="px-3 py-1 text-[12px] text-err">{tError(data.error)}</p> : null}
            <JobPanel jobs={data.jobs} datasets={data.datasets} refresh={data.refresh} />
          </>
        ) : null}
        {bottom === "nodes" ? <GraphEditor datasets={data.datasets} /> : null}
        {bottom === "history" ? <HistoryPanel /> : null}
        {bottom === "timeline" ? <TimelinePanel projectId={projectId} datasets={data.datasets} series={data.series} capabilities={capabilities} flush={save} /> : null}
      </Panel>
    </div>
  );
}
