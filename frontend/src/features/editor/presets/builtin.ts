import type { AssistantAction, ColorMapName, Dataset, Scene, SceneObject, Variable } from "@/lib/api/types";
import { defaultParams } from "../analysis/analysisDefaults";

export type Quantity = "velocity" | "pressure" | "temperature";
export type VisualizationPreset = "velocity" | "pressure" | "temperature" | "streamlines" | "volume";

/** 변수 이름으로 물리량 알아보기(서버 어시스턴트 낱말과 같다). 확신이 없으면 고르지 않는다. */
const NAMES: Record<Quantity, string[]> = {
  velocity: ["u", "v", "vel", "velocity", "speed", "flow", "uvw"],
  pressure: ["p", "pressure", "press", "pres"],
  temperature: ["t", "temp", "temperature"],
};
const MAPS: Record<Quantity, ColorMapName> = { velocity: "plasma", pressure: "coolwarm", temperature: "inferno" };

/** 이 데이터에서 물리량에 맞는 변수(시간 열은 빼고). */
export function matchQuantity(dataset: Dataset, quantity: Quantity): Variable | null {
  const time = dataset.meta?.time?.column;
  const variables = (dataset.meta?.variables ?? []).filter((v) => v.name !== time);
  const named = variables.filter((v) => NAMES[quantity].includes(v.name.toLowerCase()));
  if (quantity === "velocity") return named.find((v) => v.components === 3) ?? named[0] ?? null;
  return named.find((v) => v.components === 1) ?? null;
}

/** 이 데이터를 보이는 장면 물체. */
function shownBy(scene: Scene, dataset: Dataset, selected: SceneObject | null): SceneObject | null {
  if (selected?.type === "dataset" && selected.data?.dataset_id === dataset.id) return selected;
  return scene.objects.find((o) => o.type === "dataset" && o.data?.dataset_id === dataset.id) ?? null;
}

/** 시각화 프리셋 → 실행 계획. 쓸 수 없으면 이유 키. */
export function presetActions(
  preset: VisualizationPreset,
  dataset: Dataset,
  scene: Scene,
  selected: SceneObject | null,
): { actions: AssistantAction[]; problem: string | null } {
  const vtk = ["vtk", "vtu", "vtp", "vti"].includes(dataset.format);
  if (preset === "streamlines" || preset === "volume") {
    if (!vtk) return { actions: [], problem: "presets.problem.needsVtk" };
    if (preset === "volume" && dataset.meta?.vtk_type !== "ImageData") return { actions: [], problem: "presets.problem.needsImage" };
    const vector = (dataset.meta?.variables ?? []).find((v) => v.components === 3 && v.association === "point");
    if (preset === "streamlines" && !vector) return { actions: [], problem: "presets.problem.needsVector" };
    const params = defaultParams(preset, dataset);
    const variable = preset === "streamlines" ? vector!.key : (params as { variable: string }).variable;
    return {
      actions: [
        {
          type: "add_analysis",
          dataset_id: dataset.id,
          params,
          variable,
          component: preset === "streamlines" ? "magnitude" : null,
          color_map: preset === "streamlines" ? "plasma" : "inferno",
        },
      ],
      problem: null,
    };
  }
  const variable = matchQuantity(dataset, preset);
  if (!variable) return { actions: [], problem: "presets.problem.noMatch" };
  const component = variable.components > 1 ? "magnitude" : null;
  const target = shownBy(scene, dataset, selected);
  const display = { variable: variable.key, component, color_map: MAPS[preset] } as const;
  return {
    actions: [target ? { type: "set_display", object_id: target.id, ...display } : { type: "add_dataset", dataset_id: dataset.id, ...display }],
    problem: null,
  };
}
