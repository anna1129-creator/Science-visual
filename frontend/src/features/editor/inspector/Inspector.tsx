"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { Dataset, SceneObject, Series, Vec3 } from "@/lib/api/types";
import { ChiralitySection } from "../chirality/ChiralitySection";
import { ChiralStructureSection } from "../chirality/structures/ChiralStructureSection";
import { MoleculeSection } from "../molecules/MoleculeSection";
import { findObject, updateObject } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { sphereOfBounds } from "../viewport/cameraViews";
import { useViewport } from "../viewport/viewportStore";
import { AnalysisSection } from "./AnalysisSection";
import { DataSection } from "./DataSection";
import { AppearanceSection, GeometrySection, LightSection, ObjectSection, TransformSection } from "./sections";
import { TimeSection } from "./TimeSection";
import { TubeFields } from "@/features/studios/shots/TubeFields";

/** 고른 물체의 속성. 계산 설정(다시 계산)과 화면 설정(바로 반영)을 나눠 보여 준다. */
export function Inspector({ datasets, series, onDatasetCreated }: { datasets: Dataset[]; series: Series[]; onDatasetCreated: (id: number, position: Vec3 | null) => void }) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const selectedId = useEditor((s) => s.selectedId);
  const edit = useEditor((s) => s.edit);
  const bounds = useViewport((s) => s.bounds);
  const analysis = useViewport((s) => (selectedId ? s.analyses[selectedId] : undefined));
  const object = findObject(scene, selectedId);
  if (!object) return <p className="p-3 text-[12px] text-muted">{t("inspector.empty")}</p>;

  const patch = (p: Partial<SceneObject>) => edit((s) => updateObject(s, object.id, p));
  const extent = Math.max(10, bounds ? sphereOfBounds(bounds).radius * 4 : 10);
  const dataset = object.data ? datasets.find((d) => d.id === object.data!.dataset_id) : undefined;
  const seriesOf = object.data?.series_id ? (series.find((s) => s.id === object.data!.series_id) ?? null) : null;
  const derivation = analysis?.derivation ?? null;
  const kind = object.type === "analysis" ? derivation?.display?.kind : dataset?.display?.kind;
  const hasData = object.type === "dataset" || object.type === "analysis";

  return (
    <div key={object.id}>
      <ObjectSection object={object} patch={patch} />
      {object.type === "analysis" ? (
        <AnalysisSection object={object} dataset={dataset} derivation={derivation} error={analysis?.error ?? null} patch={patch} />
      ) : null}
      {object.type === "dataset" ? <TimeSection object={object} dataset={dataset} series={seriesOf} /> : null}
      {kind === "molecule" && dataset ? <MoleculeSection object={object} dataset={dataset} onCreated={onDatasetCreated} /> : null}
      {hasData && kind !== "molecule" ? <DataSection object={object} dataset={dataset} derivation={derivation} series={seriesOf} patch={patch} /> : null}
      <TransformSection object={object} patch={patch} extent={extent} />
      {object.type === "geometry" && object.shape?.kind === "chiral" ? <ChiralStructureSection object={object} patch={patch} /> : null}
      {object.type === "geometry" && object.shape?.kind === "tube" ? <TubeFields object={object} patch={patch} /> : null}
      {object.type === "geometry" && object.shape?.kind !== "chiral" && object.shape?.kind !== "tube" ? <GeometrySection object={object} patch={patch} /> : null}
      <ChiralitySection object={object} />
      {object.type === "light" ? <LightSection object={object} patch={patch} /> : null}
      {object.type === "geometry" || (hasData && kind !== "volume") ? (
        <AppearanceSection object={object} patch={patch} isPoints={kind === "points" || kind === "lines" || kind === "molecule"} colorless={kind === "molecule"} />
      ) : null}
      {hasData && kind === "volume" ? <AppearanceSection object={object} patch={patch} isPoints /> : null}
    </div>
  );
}
