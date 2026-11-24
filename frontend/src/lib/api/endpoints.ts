import { binary, request, sendJson, upload, url } from "./client";
import type {
  Capabilities,
  Component,
  Dataset,
  DatasetEvent,
  DatasetJob,
  Health,
  Job,
  Mapping,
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
  positions: (id: number) => binary(`/datasets/${id}/display/positions`),
  triangles: (id: number) => binary(`/datasets/${id}/display/triangles`),
  values: (id: number, index: number, component: Component) =>
    binary(`/datasets/${id}/display/values/${index}?component=${component === null ? "all" : component}`),
};

export const jobs = {
  list: (projectId: number) => request<Job[]>(`/jobs?project_id=${projectId}&limit=50`),
  cancel: (id: number) => request<Job>(`/jobs/${id}/cancel`, { method: "POST" }),
};
