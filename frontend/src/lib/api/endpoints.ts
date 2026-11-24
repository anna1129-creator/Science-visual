import { binary, request, sendJson, upload, url } from "./client";
import type {
  AnalysisParams,
  AssistantPlan,
  OutlierReport,
  Preset,
  PresetKind,
  Capabilities,
  Component,
  Dataset,
  Derivation,
  Series,
  DatasetEvent,
  DatasetJob,
  Health,
  Job,
  Mapping,
  MoleculeDisplay,
  Render,
  RenderSettings,
  Preview,
  Project,
  ProjectSummary,
  Scene,
  VersionSummary,
} from "./types";

export const system = {
  health: () => request<Health>("/health"),
  capabilities: () => request<Capabilities>("/capabilities"),
};

export const projects = {
  list: () => request<ProjectSummary[]>("/projects"),
  get: (id: number) => request<Project>(`/projects/${id}`),
  create: (name: string, description = "") => sendJson<Project>("/projects", "POST", { name, description }),
  update: (id: number, patch: { name?: string; description?: string }) =>
    sendJson<Project>(`/projects/${id}`, "PATCH", patch),
  remove: (id: number) => request<void>(`/projects/${id}`, { method: "DELETE" }),
  duplicate: (id: number, name: string) => sendJson<Project>(`/projects/${id}/duplicate`, "POST", { name }),
  saveScene: (id: number, scene: Scene, baseRevision: number) =>
    sendJson<{ scene_revision: number; updated_at: string }>(`/projects/${id}/scene`, "PUT", {
      scene,
      base_revision: baseRevision,
    }),
  versions: (id: number) => request<VersionSummary[]>(`/projects/${id}/versions`),
  version: (id: number, versionId: number) => request<VersionSummary & { scene: Scene }>(`/projects/${id}/versions/${versionId}`),
  saveVersion: (id: number, label: string) => sendJson<VersionSummary>(`/projects/${id}/versions`, "POST", { label }),
  restore: (id: number, versionId: number) =>
    request<Project>(`/projects/${id}/versions/${versionId}/restore`, { method: "POST" }),
  exportUrl: (id: number) => url(`/projects/${id}/export`),
  importBundle: (file: File) => upload<Project>("/projects/import", file),
};

export const datasets = {
  list: (projectId: number) => request<Dataset[]>(`/projects/${projectId}/datasets`),
  get: (id: number) => request<Dataset>(`/datasets/${id}`),
  upload: (projectId: number, file: File) => upload<DatasetJob>(`/projects/${projectId}/datasets`, file),
  sample: (projectId: number, name: string) => sendJson<DatasetJob>(`/projects/${projectId}/samples`, "POST", { name }),
  remove: (id: number) => request<void>(`/datasets/${id}`, { method: "DELETE" }),
  events: (id: number) => request<DatasetEvent[]>(`/datasets/${id}/events`),
  preview: (id: number) => request<Preview>(`/datasets/${id}/preview`),
  setUnits: (id: number, body: { variables?: Record<string, string | null>; length_unit?: string | null }) =>
    sendJson<Dataset>(`/datasets/${id}/units`, "PATCH", body),
  setMapping: (id: number, mapping: Mapping) => sendJson<DatasetJob>(`/datasets/${id}/mapping`, "PUT", mapping),
  originalUrl: (id: number) => url(`/datasets/${id}/original`),
  positions: (id: number, timeIndex = 0) => binary(`/datasets/${id}/display/positions?time_index=${timeIndex}`),
  triangles: (id: number) => binary(`/datasets/${id}/display/triangles`),
  values: (id: number, index: number, component: Component, timeIndex = 0) =>
    binary(`/datasets/${id}/display/values/${index}?component=${componentParam(component)}&time_index=${timeIndex}`),
  molecule: (id: number) => request<MoleculeDisplay>(`/datasets/${id}/display/molecule`),
  mirror: (id: number) => sendJson<DatasetJob>(`/datasets/${id}/mirror`, "POST", {}),
  outliers: (id: number, variable: string, component: "magnitude" | number) =>
    request<OutlierReport>(`/datasets/${id}/outliers?variable=${encodeURIComponent(variable)}&component=${component}`),
};

export const assistant = {
  plan: (projectId: number, text: string, scene: Scene, selectedObjectId: string | null) =>
    sendJson<AssistantPlan>(`/projects/${projectId}/assistant`, "POST", { text, scene, selected_object_id: selectedObjectId }),
};

export const presets = {
  list: (kind?: PresetKind) => request<Preset[]>(`/presets${kind ? `?kind=${kind}` : ""}`),
  save: (kind: PresetKind, name: string, data: unknown) => sendJson<Preset>("/presets", "POST", { kind, name, data }),
  remove: (id: number) => request<void>(`/presets/${id}`, { method: "DELETE" }),
};

/** 성분 → 요청 값. */
export function componentParam(component: Component): string {
  return component === null ? "all" : String(component);
}

export const analyses = {
  request: (datasetId: number, params: AnalysisParams) =>
    sendJson<{ derivation: Derivation; job: Job | null }>(`/datasets/${datasetId}/analyses`, "POST", { params }),
  get: (id: number) => request<Derivation>(`/analyses/${id}`),
  positions: (id: number) => binary(`/analyses/${id}/display/positions`),
  triangles: (id: number) => binary(`/analyses/${id}/display/triangles`),
  segments: (id: number) => binary(`/analyses/${id}/display/segments`),
  values: (id: number, index: number, component: Component) =>
    binary(`/analyses/${id}/display/values/${index}?component=${componentParam(component)}`),
  volume: (id: number) => binary(`/analyses/${id}/display/volume`),
};

export const series = {
  list: (projectId: number) => request<Series[]>(`/projects/${projectId}/series`),
  create: (projectId: number, name: string, datasetIds: number[]) =>
    sendJson<Series>(`/projects/${projectId}/series`, "POST", { name, dataset_ids: datasetIds }),
  remove: (id: number) => request<void>(`/series/${id}`, { method: "DELETE" }),
};

export const jobs = {
  list: (projectId: number) => request<Job[]>(`/jobs?project_id=${projectId}&limit=50`),
  get: (id: number) => request<Job>(`/jobs/${id}`),
  cancel: (id: number) => request<Job>(`/jobs/${id}/cancel`, { method: "POST" }),
};

export const renders = {
  start: (projectId: number, settings: RenderSettings) => sendJson<{ render: Render; job: Job }>(`/projects/${projectId}/renders`, "POST", { settings }),
  list: (projectId?: number) => request<Render[]>(projectId ? `/renders?project_id=${projectId}` : "/renders"),
  get: (id: number) => request<Render>(`/renders/${id}`),
  remove: (id: number) => request<void>(`/renders/${id}`, { method: "DELETE" }),
  fileUrl: (id: number, name: string) => url(`/renders/${id}/files/${encodeURIComponent(name)}`),
};
