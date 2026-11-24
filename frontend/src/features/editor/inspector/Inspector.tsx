"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { Dataset, SceneObject } from "@/lib/api/types";
import { findObject, updateObject } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { sphereOfBounds } from "../viewport/cameraViews";
import { useViewport } from "../viewport/viewportStore";
import { DataSection } from "./DataSection";
import { AppearanceSection, GeometrySection, LightSection, ObjectSection, TransformSection } from "./sections";

/** 고른 물체의 속성. 종류에 따라 칸이 바뀐다. */
export function Inspector({ datasets }: { datasets: Dataset[] }) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const selectedId = useEditor((s) => s.selectedId);
  const edit = useEditor((s) => s.edit);
  const bounds = useViewport((s) => s.bounds);
  const object = findObject(scene, selectedId);
  if (!object) return <p className="p-3 text-[12px] text-muted">{t("inspector.empty")}</p>;

  const patch = (p: Partial<SceneObject>) => edit((s) => updateObject(s, object.id, p));
  const extent = Math.max(10, bounds ? sphereOfBounds(bounds).radius * 4 : 10);
  const dataset = object.data ? datasets.find((d) => d.id === object.data!.dataset_id) : undefined;
  const isPoints = dataset?.display?.kind === "points";

  return (
    <div key={object.id}>
      <ObjectSection object={object} patch={patch} />
      <TransformSection object={object} patch={patch} extent={extent} />
      {object.type === "dataset" ? <DataSection object={object} dataset={dataset} patch={patch} /> : null}
      {object.type === "geometry" ? <GeometrySection object={object} patch={patch} /> : null}
      {object.type === "light" ? <LightSection object={object} patch={patch} /> : null}
      {object.type === "geometry" || object.type === "dataset" ? <AppearanceSection object={object} patch={patch} isPoints={isPoints} /> : null}
    </div>
  );
}
