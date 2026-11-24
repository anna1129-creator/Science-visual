"use client";

import { useCallback, useEffect, useState } from "react";
import { Notice, Panel } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { projects, system } from "@/lib/api/endpoints";
import type { Capabilities, Dataset } from "@/lib/api/types";
import { DataPanel } from "./data/DataPanel";
import { SceneHierarchy } from "./hierarchy/SceneHierarchy";
import { Inspector } from "./inspector/Inspector";
import { JobPanel } from "./jobs/JobPanel";
import { SaveStatus } from "./SaveStatus";
import { datasetObject } from "./state/defaults";
import { addObject, usesDataset } from "./state/sceneOps";
import { useEditor } from "./state/store";
import { useAutosave } from "./state/useAutosave";
import { useProjectData } from "./state/useProjectData";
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
  const [right, setRight] = useState<"inspector" | "versions">("inspector");

  const autoAdd = useCallback(
    (dataset: Dataset) => {
      if (!dataset.display || dataset.display.kind === "none") return;
      if (usesDataset(useEditor.getState().scene, dataset.id)) return;
      edit((s) => addObject(s, datasetObject(dataset)));
      useEditor.getState().send({ kind: "fit" });
    },
    [edit],
  );
  const data = useProjectData(loadedId === projectId ? projectId : null, autoAdd);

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
    <div className="grid h-full min-h-[640px] grid-cols-1 grid-rows-[auto_minmax(360px,1fr)_auto_auto_180px] lg:grid-cols-[260px_minmax(0,1fr)_320px] lg:grid-rows-[auto_minmax(0,1fr)_180px]">
      <div className="flex h-9 items-center gap-3 border-b border-line bg-panel px-3 lg:col-span-3">
        <h1 className="truncate text-[13px] font-semibold">{projectName}</h1>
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
          <ColorBar scene={scene} selectedId={selectedId} datasets={data.datasets} series={data.series} />
          <ViewportStatus scene={scene} datasets={data.datasets} />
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
              ["versions", t("editor.versions")],
            ]}
          />
        }
      >
        {right === "inspector" ? <Inspector datasets={data.datasets} series={data.series} /> : <VersionPanel projectId={projectId} flush={save} />}
      </Panel>

      <Panel className="order-5 border-t lg:order-none lg:col-span-3" title={t("editor.jobs")}>
        {data.error ? <p className="px-3 py-1 text-[12px] text-err">{tError(data.error)}</p> : null}
        <JobPanel jobs={data.jobs} datasets={data.datasets} refresh={data.refresh} />
      </Panel>
    </div>
  );
}
