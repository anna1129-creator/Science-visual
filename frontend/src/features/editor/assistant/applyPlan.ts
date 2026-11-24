import type { AnalysisKind, AssistantAction, Dataset, Scene, SceneView } from "@/lib/api/types";
import { analysisObject, datasetObject } from "../state/defaults";
import { addObject, updateObject } from "../state/sceneOps";

export const STYLES: Record<"paper" | "presentation" | "cinematic", Partial<SceneView>> = {
  paper: { background: "#ffffff", grid: false, axes: false },
  presentation: { background: "#0d1117", grid: false, axes: true },
  cinematic: { background: "#000000", grid: false, axes: false },
};

export interface Applied {
  scene: Scene;
  added: string[];
  cameras: Extract<AssistantAction, { type: "camera" }>["preset"][];
  outliers: Extract<AssistantAction, { type: "outliers" }>[];
  skipped: AssistantAction[];
}

/** 실행 계획을 장면에 반영(한 번의 편집). 카메라 · 이상값은 부르는 쪽이 처리한다. */
export function applyPlan(
  scene: Scene,
  actions: AssistantAction[],
  datasets: Dataset[],
  name: (kind: AnalysisKind, filename: string) => string,
): Applied {
  const result: Applied = { scene, added: [], cameras: [], outliers: [], skipped: [] };
  const byId = new Map(datasets.map((d) => [d.id, d]));
  for (const action of actions) {
    switch (action.type) {
      case "add_dataset": {
        const dataset = byId.get(action.dataset_id);
        if (!dataset) {
          result.skipped.push(action);
          break;
        }
        const obj = datasetObject(dataset);
        if (action.variable) obj.data = { ...obj.data!, variable: action.variable, component: action.component };
        if (action.color_map) obj.data = { ...obj.data!, color_map: action.color_map };
        result.scene = addObject(result.scene, obj);
        result.added.push(obj.id);
        break;
      }
      case "set_display": {
        const target = result.scene.objects.find((o) => o.id === action.object_id);
        if (!target?.data) {
          result.skipped.push(action);
          break;
        }
        const data = { ...target.data };
        if (action.variable) {
          data.variable = action.variable;
          data.component = action.component;
          data.range = { mode: "auto", min: null, max: null };
        }
        if (action.color_map) data.color_map = action.color_map;
        result.scene = updateObject(result.scene, target.id, { data });
        break;
      }
      case "add_analysis": {
        const dataset = byId.get(action.dataset_id);
        if (!dataset) {
          result.skipped.push(action);
          break;
        }
        const obj = analysisObject(dataset, action.params, name(action.params.kind, dataset.filename));
        if (action.variable) obj.data = { ...obj.data!, variable: action.variable, component: action.component };
        if (action.color_map) obj.data = { ...obj.data!, color_map: action.color_map };
        result.scene = addObject(result.scene, obj);
        result.added.push(obj.id);
        break;
      }
      case "set_view": {
        const patch: Partial<SceneView> = {};
        if (action.background) patch.background = action.background;
        if (action.grid !== null && action.grid !== undefined) patch.grid = action.grid;
        if (action.axes !== null && action.axes !== undefined) patch.axes = action.axes;
        result.scene = { ...result.scene, view: { ...result.scene.view, ...patch } };
        break;
      }
      case "style":
        result.scene = { ...result.scene, view: { ...result.scene.view, ...STYLES[action.name] } };
        break;
      case "camera":
        result.cameras.push(action.preset);
        break;
      case "outliers":
        result.outliers.push(action);
        break;
    }
  }
  return result;
}
