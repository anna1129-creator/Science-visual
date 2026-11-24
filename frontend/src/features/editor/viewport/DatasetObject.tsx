"use client";

import type { Plane } from "three";
import type { Dataset, SceneObject, Series } from "@/lib/api/types";
import { MoleculeObject } from "../molecules/MoleculeObject";
import { resolveVariable } from "./colorRange";
import { BoundsBox, DisplayObject } from "./DisplayObject";
import { datasetSource } from "./geometryCache";

interface Props {
  object: SceneObject;
  dataset: Dataset | undefined;
  series: Series | undefined;
  wireframe: boolean;
  planes: Plane[];
  /** 물체 · 위 그룹 변환에 반사가 있는지(분자 R/S 표시를 뒤집는 데 씀). */
  mirrored?: boolean;
  onPick: () => void;
}

/** 데이터셋 물체(시계열이면 지금 시각의 데이터셋, CSV 여러 시각이면 고른 시각). */
export function DatasetObject({ object, dataset, series, wireframe, planes, mirrored = false, onPick }: Props) {
  const binding = object.data!;
  const display = dataset?.display ?? null;
  if (display?.kind === "bbox" && display.bounds) return <BoundsBox bounds={display.bounds} onPick={onPick} />;
  if (display?.kind === "molecule" && dataset) return <MoleculeObject object={object} dataset={dataset} mirrored={mirrored} planes={planes} onPick={onPick} />;
  const source = dataset ? datasetSource(dataset, binding.time_index) : null;
  return (
    <DisplayObject
      object={object}
      source={source}
      origin={display?.origin ?? [0, 0, 0]}
      bounds={display?.bounds ?? null}
      volume={null}
      variable={resolveVariable(binding, dataset, null, series)}
      wireframe={wireframe}
      planes={planes}
      onPick={onPick}
    />
  );
}
