"use client";

import { useCallback, useEffect, useState } from "react";
import { Button, Notice, Panel } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { projects, system } from "@/lib/api/endpoints";
import type { Capabilities, Dataset, Vec3 } from "@/lib/api/types";
import { TimelinePanel } from "./animation/TimelinePanel";
import { useShownScene } from "./animation/useShownScene";
import { AssistantPanel } from "./assistant/AssistantPanel";
import { ChatEditPanel } from "@/features/studios/chat/ChatEditPanel";
import { SceneWords } from "./assistant/SceneWords";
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
import { OpenFoamPanel } from "./simulation/OpenFoamPanel";
import { ModePicker } from "@/features/studios/ModePicker";
import { StylePanel } from "@/features/studios/StylePanel";
import { PaperLibrary } from "@/features/papers/PaperLibrary";
import { AnimationPanel } from "@/features/studios/animation/AnimationPanel";
import { ChartEditor } from "@/features/studios/dataviz/ChartEditor";
import { ChartView } from "@/features/studios/dataviz/ChartView";
import { TablesPanel } from "@/features/studios/dataviz/TablesPanel";
import { SimPanel } from "@/features/studios/simulation/SimPanel";
import { ShapeGallery } from "@/features/studios/shots/ShapeGallery";
import { ShotList } from "@/features/studios/shots/ShotList";
import { StartChooser } from "@/features/studios/shots/StartChooser";
import { useStart } from "@/features/studios/shots/startStore";
import { SimResultView } from "@/features/studios/simulation/SimResultView";
import { LAYOUT, MODE_ACCENT, lastProjectKey, type BottomTab, type LeftTab, type RightTab } from "@/features/studios/modes";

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

/** 편집기: 가운데 뷰포트는 같고, 둘레 칸은 프로젝트 모드(3D 애니메이션 · 데이터 시각화 · 과학 시뮬레이션)마다 다르다(LAYOUT). */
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
  const mode = scene.mode ?? null;
  const layout = LAYOUT[mode ?? "dataviz"];
  const [left, setLeft] = useState<LeftTab>("scene");
  const [right, setRight] = useState<RightTab>("style");
  const [bottom, setBottom] = useState<BottomTab>("jobs");
  const [center, setCenter] = useState<"chart" | "view3d">("chart");
  const [started, setStarted] = useState(false);
  const setPhotoOpen = useStart((s) => s.setPhotoOpen);
  const timeline = useEditor((s) => s.timeline);
  const setTimeline = useEditor((s) => s.setTimeline);

  useEffect(() => {
    // 모드가 정해지면 그 모드의 첫 칸들로(주소의 ?panel= 이 있으면 그 칸)
    const panel = new URLSearchParams(window.location.search).get("panel");
    setLeft(layout.left[0]);
    setRight(panel === "publication" ? "publication" : layout.right[0]);
    setBottom(panel === "timeline" && layout.bottom.includes("timeline") ? "timeline" : layout.bottom[0]);
    const s = useEditor.getState().scene;
    setCenter(mode === "dataviz" && !(s.charts ?? []).length && s.objects.length ? "view3d" : "chart");
  }, [mode]); // eslint-disable-line react-hooks/exhaustive-deps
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
      const project = await projects.get(projectId);
      // 예전 프로젝트는 서버가 짐작한 모드를 장면에 넣어 둔다(다음 저장 때 함께 저장)
      load(project.scene.mode || !project.mode ? project : { ...project, scene: { ...project.scene, mode: project.mode } });
      try {
        window.localStorage.setItem(LAST_PROJECT, String(projectId));
        const known = project.scene.mode ?? project.mode;
        if (known) window.localStorage.setItem(lastProjectKey(known), String(projectId));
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
  if (!mode) {
    return (
      <div className="mx-auto flex max-w-3xl flex-col gap-3 p-6">
        <h1 className="text-[15px] font-semibold">{t("studio.chooseTitle", { name: projectName })}</h1>
        <p className="text-[12px] text-muted">{t("studio.chooseAbout")}</p>
        <ModePicker value={null} onChange={(picked) => edit((s) => ({ ...s, mode: picked }))} />
      </div>
    );
  }
  const leftLabel: Record<LeftTab, string> = { shapes: t("shapes.tab"), tables: t("dv.tables"), scene: t("editor.hierarchy"), data: t("editor.data"), compute: t("studio.compute") };
  const rightLabel: Record<RightTab, string> = {
    build: t("anim.tab"), chart: t("dv.chartTab"), style: t("style.tab"), paper: t("paper.tab"), inspector: t("editor.inspector"), assistant: t("editor.assistant"), chat: t("chat.tab"), presets: t("editor.presets"),
    versions: t("editor.versions"), publication: t("editor.publication"),
  };
  const bottomLabel: Record<BottomTab, string> = { shots: t("shots.tab"), jobs: t("editor.jobs"), nodes: t("editor.nodes"), history: t("editor.history"), timeline: t("editor.timeline") };

  return (
    <div
      className={`grid h-full min-h-[640px] grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)_340px] ${
        bottom === "nodes" || bottom === "timeline" || bottom === "shots"
          ? "grid-rows-[auto_minmax(320px,1fr)_auto_auto_420px] lg:grid-rows-[auto_minmax(0,1fr)_minmax(300px,45%)]"
          : "grid-rows-[auto_minmax(360px,1fr)_auto_auto_200px] lg:grid-rows-[auto_minmax(0,1fr)_200px]"
      }`}
    >
      <div className="flex h-9 items-center gap-2 border-b border-line bg-panel px-3 lg:col-span-3">
        <span className="shrink-0 rounded px-1.5 py-0.5 text-[11px] font-semibold text-black" style={{ background: MODE_ACCENT[mode] }}>
          {t(`studio.${mode}`)}
        </span>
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
            items={layout.left.map((k) => [k, leftLabel[k]] as [LeftTab, string])}
          />
        }
      >
        {left === "shapes" ? <ShapeGallery projectId={projectId} onOpenData={() => setLeft("data")} onDatasetCreated={(id) => { data.addWhenReady(id); void data.refresh(); }} /> : null}
        {left === "tables" ? <TablesPanel projectId={projectId} /> : null}
        {left === "scene" ? <SceneHierarchy /> : null}
        {left === "data" ? (
          <DataPanel projectId={projectId} mode={mode} datasets={data.datasets} series={data.series} capabilities={capabilities} refresh={data.refresh} addWhenReady={data.addWhenReady} />
        ) : null}
        {left === "compute" ? (
          <div className="overflow-auto">
            <SimPanel projectId={projectId} />
            <details className="m-2 rounded border border-line p-2">
              <summary className="cursor-pointer text-[12px] font-medium">{t("sim.openfoam")}</summary>
              <OpenFoamPanel projectId={projectId} datasets={data.datasets} refresh={data.refresh} addWhenReady={data.addWhenReady} />
            </details>
          </div>
        ) : null}
      </Panel>

      <div className="order-2 flex min-h-0 flex-col lg:order-none">
        {mode === "dataviz" || mode === "simulation" ? (
          <div className="flex gap-1 border-b border-line bg-panel px-2 py-1">
            <Tabs value={center} onChange={setCenter} items={[["chart", mode === "dataviz" ? t("dv.centerChart") : t("sim.centerResult")], ["view3d", t("dv.center3d")]]} />
          </div>
        ) : null}
        {mode === "dataviz" && center === "chart" ? <div className="min-h-0 flex-1 overflow-auto"><ChartView projectId={projectId} /></div> : null}
        {mode === "simulation" && center === "chart" ? <div className="min-h-0 flex-1 overflow-auto"><SimResultView projectId={projectId} /></div> : null}
        <div className={(mode === "dataviz" || mode === "simulation") && center === "chart" ? "hidden" : "flex min-h-0 flex-1 flex-col"}>
        <ViewportToolbar />
        <div className="relative min-h-0 flex-1">
          <Viewport datasets={data.datasets} series={data.series} />
          {(mode === "animation" || mode === "molecular") && !started && scene.objects.length === 0 && data.datasets.length === 0 ? (
            <StartChooser projectId={projectId}
              onPhoto={() => { setPhotoOpen(true); setLeft("shapes"); setStarted(true); }}
              onBlank={() => { setPhotoOpen(false); setLeft("shapes"); setStarted(true); }} />
          ) : null}
          <ColorBar scene={shown.scene} selectedId={selectedId} datasets={data.datasets} series={data.series} />
          <ViewportStatus scene={shown.scene} datasets={data.datasets} />
          {shown.animated && shown.scene.animation.captions_on !== false ? <CaptionOverlay captions={shown.scene.animation.captions} time={timeline.time} /> : null}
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
        <SceneWords projectId={projectId} />
        </div>
      </div>

      <Panel
        className="order-4 border-l lg:order-none"
        title={
          <Tabs
            value={right}
            onChange={setRight}
            items={layout.right.map((k) => [k, rightLabel[k]] as [RightTab, string])}
          />
        }
      >
        {right === "build" ? (
          <AnimationPanel projectId={projectId} datasets={data.datasets} series={data.series} flush={save}
            onDatasetCreated={(id, position) => { data.addWhenReady(id, position); void data.refresh(); }} />
        ) : null}
        {right === "chart" ? <ChartEditor projectId={projectId} /> : null}
        {right === "style" ? <StylePanel /> : null}
        {right === "paper" ? <PaperLibrary compact /> : null}
        {right === "inspector" ? <Inspector datasets={data.datasets} series={data.series} onDatasetCreated={(id, position) => { data.addWhenReady(id, position); void data.refresh(); }} /> : null}
        {right === "chat" ? <ChatEditPanel /> : null}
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
            items={layout.bottom.map((k) => [k, bottomLabel[k]] as [BottomTab, string])}
          />
        }
      >
        {bottom === "jobs" ? (
          <>
            {data.error ? <p className="px-3 py-1 text-[12px] text-err">{tError(data.error)}</p> : null}
            <JobPanel jobs={data.jobs} datasets={data.datasets} refresh={data.refresh} />
          </>
        ) : null}
        {bottom === "shots" ? <ShotList projectId={projectId} flush={save} /> : null}
        {bottom === "nodes" ? <GraphEditor datasets={data.datasets} /> : null}
        {bottom === "history" ? <HistoryPanel /> : null}
        {bottom === "timeline" ? <TimelinePanel projectId={projectId} datasets={data.datasets} series={data.series} capabilities={capabilities} flush={save} /> : null}
      </Panel>
    </div>
  );
}
