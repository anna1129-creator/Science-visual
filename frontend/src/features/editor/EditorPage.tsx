"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type WheelEvent } from "react";
import { Button, Notice, Panel, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { projects, system } from "@/lib/api/endpoints";
import type { Capabilities, Dataset, StudioMode, Vec3 } from "@/lib/api/types";
import { TimelinePanel } from "./animation/TimelinePanel";
import { useShownScene } from "./animation/useShownScene";
import { AssistantPanel } from "./assistant/AssistantPanel";
import { ChatEditPanel } from "@/features/studios/chat/ChatEditPanel";
import { SceneWords } from "./assistant/SceneWords";
import { SceneFromText } from "./assistant/SceneFromText";
import { DataPanel } from "./data/DataPanel";
import { GraphEditor } from "./graph/GraphEditor";
import { HistoryPanel } from "./history/HistoryPanel";
import { PresetsPanel } from "./presets/PresetsPanel";
import { PublicationPanel } from "./publication/PublicationPanel";
import { SceneHierarchy } from "./hierarchy/SceneHierarchy";
import { Inspector } from "./inspector/Inspector";
import { JobPanel } from "./jobs/JobPanel";
import { SaveStatus } from "./SaveStatus";
import { EditorIcon, IconButton } from "./EditorIcon";
import { usePanels } from "./usePanels";
import { datasetObject } from "./state/defaults";
import { addObject, usesDataset } from "./state/sceneOps";
import { useEditor } from "./state/store";
import { useAutosave } from "./state/useAutosave";
import { useProjectData } from "./state/useProjectData";
import { CaptionOverlay } from "./animation/CaptionsSection";
import { useWaitingBuilds } from "./chirality/structures/build";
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
import { ChartWords } from "@/features/studios/dataviz/ChartWords";
import { TablesPanel } from "@/features/studios/dataviz/TablesPanel";
import { SimPanel } from "@/features/studios/simulation/SimPanel";
import { ShapeGallery } from "@/features/studios/shots/ShapeGallery";
import { ShotList } from "@/features/studios/shots/ShotList";
import { StartChooser } from "@/features/studios/shots/StartChooser";
import { useStart } from "@/features/studios/shots/startStore";
import { SimResultView } from "@/features/studios/simulation/SimResultView";
import { SceneObjectsPanel } from "@/features/studios/shots/SceneObjectsPanel";
import { RenderDialog } from "./animation/RenderDialog";
import { LAYOUT, MODE_ACCENT, MODES, lastProjectKey, type BottomTab, type LeftTab, type RightTab } from "@/features/studios/modes";

const LAST_PROJECT = "svs.lastProject";

function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: [T, string][] }) {
  return (
    <div className="flex gap-0.5 overflow-x-auto whitespace-nowrap [scrollbar-width:none]" role="tablist"
      onWheel={(e: WheelEvent<HTMLDivElement>) => { if (e.deltaY) e.currentTarget.scrollLeft += e.deltaY; }}>
      {items.map(([key, label]) => (
        <button
          key={key}
          role="tab"
          aria-selected={value === key}
          onClick={() => onChange(key)}
          className={`shrink-0 rounded px-2 py-0.5 text-[11px] font-semibold tracking-wide uppercase ${value === key ? "bg-accent/15 text-ink" : "text-muted hover:text-ink"}`}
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
  const waitingBuilds = useWaitingBuilds();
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
  const [rendering, setRendering] = useState(false);
  const setPhotoOpen = useStart((s) => s.setPhotoOpen);
  const timeline = useEditor((s) => s.timeline);
  const setTimeline = useEditor((s) => s.setTimeline);
  const [panels, togglePanel] = usePanels();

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
    scenes: t("vs.tab"), build: t("anim.tab"), words: t("ft.sceneTab"), chart: t("dv.chartTab"), style: t("style.tab"), paper: t("paper.tab"), inspector: t("editor.inspector"), assistant: t("editor.assistant"), chat: t("chat.tab"), presets: t("editor.presets"),
    versions: t("editor.versions"), publication: t("editor.publication"),
  };
  const bottomLabel: Record<BottomTab, string> = { shots: t("shots.tab"), jobs: t("editor.jobs"), nodes: t("editor.nodes"), history: t("editor.history"), timeline: t("editor.timeline") };

  const tall = bottom === "nodes" || bottom === "timeline" || bottom === "shots";
  const chartCenter = (mode === "dataviz" || mode === "simulation") && center === "chart";
  return (
    <div
      data-mode={mode}
      // 칸은 접을 수 있고(위 막대 오른쪽 버튼, 기억함) 가운데가 그만큼 넓어진다. 자리는 줄 · 칸 번호로 고정해 접힌 칸이 빠져도 안 밀린다.
      className={`grid h-full min-h-[560px] grid-cols-1 lg:grid-cols-[var(--ed-left)_minmax(0,1fr)_var(--ed-right)] ${
        tall
          ? "grid-rows-[auto_minmax(320px,1fr)_auto_auto_420px] lg:grid-rows-[auto_minmax(0,1fr)_var(--ed-bottom)]"
          : "grid-rows-[auto_minmax(360px,1fr)_auto_auto_200px] lg:grid-rows-[auto_minmax(0,1fr)_var(--ed-bottom)]"
      }`}
      style={{
        "--ed-left": panels.left ? "260px" : "0px",
        "--ed-right": panels.right ? "340px" : "0px",
        "--ed-bottom": panels.bottom ? (tall ? "minmax(240px,36%)" : "200px") : "0px",
      } as React.CSSProperties}
    >
      <div className="mode-bar flex h-10 items-center gap-1.5 px-2 lg:col-span-3 lg:row-start-1">
        <Link href={`/studio?mode=${mode}`} title={t("editor.back")} aria-label={t("editor.back")}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded text-muted hover:bg-panel-2 hover:text-ink">
          <EditorIcon name="back" />
        </Link>
        <label className="flex h-7 shrink-0 items-center gap-1 rounded pl-1.5" title={t("studio.switchHelp")}>
          <span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: MODE_ACCENT[mode] }} />
          <div className="w-36"><Select aria-label={t("studio.pick")} value={mode} onChange={(e) => edit((s) => ({ ...s, mode: e.target.value as StudioMode }))}>
            {MODES.map((m) => <option key={m} value={m}>{t(`studio.${m}`)}</option>)}
          </Select></div>
        </label>
        <h1 className="min-w-0 truncate text-[13px] font-semibold">{projectName}</h1>
        <span className="mx-1 h-5 w-px shrink-0 bg-line" />
        <IconButton icon="undo" label={`${t("history.undo")} (Ctrl+Z)`} disabled={!canUndo} onClick={undo} />
        <IconButton icon="redo" label={`${t("history.redo")} (Ctrl+Shift+Z)`} disabled={!canRedo} onClick={redo} />
        {mode === "dataviz" || mode === "simulation" ? (
          <div className="ml-2 flex shrink-0 rounded border border-line p-0.5" role="tablist">
            {([["chart", mode === "dataviz" ? t("dv.centerChart") : t("sim.centerResult")], ["view3d", t("dv.center3d")]] as const).map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={center === key} onClick={() => setCenter(key)}
                className={`rounded px-2 py-0.5 text-[11px] font-semibold ${center === key ? "bg-accent/20 text-ink" : "text-muted hover:text-ink"}`}>
                {label}
              </button>
            ))}
          </div>
        ) : null}
        <div className="ml-auto flex min-w-0 items-center gap-1">
          <SaveStatus save={save} reload={() => void open()} />
          {scene.objects.length ? <Button variant="primary" onClick={() => setRendering(true)}>{t("studio.makeVideo")}</Button> : null}
          <span className="mx-1 hidden h-5 w-px shrink-0 bg-line lg:block" />
          <div className="hidden gap-0.5 lg:flex">
            <IconButton icon="panelLeft" label={t("editor.panelLeft")} active={panels.left} onClick={() => togglePanel("left")} />
            <IconButton icon="panelBottom" label={t("editor.panelBottom")} active={panels.bottom} onClick={() => togglePanel("bottom")} />
            <IconButton icon="panelRight" label={t("editor.panelRight")} active={panels.right} onClick={() => togglePanel("right")} />
          </div>
        </div>
      </div>

      <Panel
        className={`order-3 border-r lg:order-none lg:col-start-1 lg:row-start-2 ${panels.left ? "" : "lg:hidden"}`}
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

      <div className="order-2 flex min-h-0 flex-col lg:order-none lg:col-start-2 lg:row-start-2">
        {mode === "dataviz" && center === "chart" ? <><div className="min-h-0 flex-1 overflow-auto"><ChartView projectId={projectId} /></div><ChartWords projectId={projectId} /></> : null}
        {mode === "simulation" && center === "chart" ? <div className="min-h-0 flex-1 overflow-auto"><SimResultView projectId={projectId} /></div> : null}
        <div className={chartCenter ? "hidden" : "flex min-h-0 flex-1 flex-col"}>
        <ViewportToolbar />
        <div className="relative min-h-0 flex-1">
          <Viewport datasets={data.datasets} series={data.series} />
          {(mode === "animation" || mode === "molecular") && !started && scene.objects.length === 0 && data.datasets.length === 0 ? (
            <StartChooser projectId={projectId}
              onPhoto={() => { setPhotoOpen(true); setLeft("shapes"); setStarted(true); }}
              onBlank={() => { setPhotoOpen(false); setLeft("shapes"); setStarted(true); }}
              onText={() => { setRight("words"); setStarted(true); }} />
          ) : null}
          <ColorBar scene={shown.scene} selectedId={selectedId} datasets={data.datasets} series={data.series} />
          <ViewportStatus scene={shown.scene} datasets={data.datasets} />
          {waitingBuilds ? <p role="status" className="absolute right-2 bottom-2 rounded border border-accent bg-panel/95 px-3 py-1.5 text-[12px]">{t("chiral.buildingMany", { n: waitingBuilds })}</p> : null}
          {shown.animated && shown.scene.animation.captions_on !== false ? <CaptionOverlay captions={shown.scene.animation.captions} time={timeline.time} background={shown.scene.view.background} /> : null}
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
        className={`order-4 border-l lg:order-none lg:col-start-3 lg:row-start-2 ${panels.right ? "" : "lg:hidden"}`}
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
        {right === "scenes" ? <SceneObjectsPanel onShape={() => setRight("build")} /> : null}
        {right === "words" ? <SceneFromText projectId={projectId} /> : null}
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
        className={`order-5 border-t lg:order-none lg:col-span-3 lg:row-start-3 ${panels.bottom ? "" : "lg:hidden"}`}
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
      {rendering ? <RenderDialog projectId={projectId} time={timeline.time} flush={save} onClose={() => setRendering(false)} /> : null}
    </div>
  );
}
