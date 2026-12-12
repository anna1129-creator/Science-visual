import { binary, request, sendJson, upload, url } from "./client";
import type { ChartData, ChartSpec, TableMeta } from "@/features/studios/dataviz/chartTypes";
import type { SimFrame, SimModel, SimRun } from "@/features/studios/simulation/simTypes";
import type { ImageDoc, ImageEditSpec, Layer, SceneArt, SceneChoices, TakenApart } from "@/features/imageedit/types";
import type {
  GenMediaIn,
  Look,
  GenMediaItem,
  GpuRun,
  RunPodGpu,
  CostItem,
  CostJob,
  CostService,
  CostSettings,
  CostSnapshot,
  CostSummary,
  FinalStatus,
  Storyboard,
  LibraryPaper,
  PaperRead,
  StudioMode,
  StoryboardExample,
  PaperEstimate,
  PaperResult,
  PaperStatus,
  RagAnswer,
  RagIndex,
  GpuReport,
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
  FigureAsset,
  FigureInfo,
  FigurePreview,
  FigureSpec,
  AiFeature,
  CavityParams,
  ChiralBuild,
  Publication,
  PublicationCheck,
  VenueCatalog,
  ChiralCatalog,
  ChiralStructure,
  Simulation,
  SimulationEngine,
  SimulationPlan,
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
  create: (name: string, description = "", mode: StudioMode | null = null) => sendJson<Project>("/projects", "POST", { name, description, mode }),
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
  foamSplit: (id: number) => sendJson<DatasetJob[]>(`/datasets/${id}/foam-split`, "POST", {}),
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

function paperForm(file: File, focus: string): FormData {
  const form = new FormData();
  form.append("file", file);
  form.append("focus", focus);
  return form;
}

export const costs = {
  settings: () => request<{ settings: CostSettings; fixed: Record<string, boolean>; builtin_llm_prices: Record<string, { input: number; output: number }>; builtin_source: string }>("/costs/settings"),
  saveSettings: (patch: Partial<CostSettings>) => sendJson<{ settings: CostSettings }>("/costs/settings", "PUT", patch),
  summary: () => request<CostSummary>("/costs/summary"),
  snapshot: () => request<CostSnapshot>("/costs/snapshot"),
  createJob: (body: { project_id: number | null; kind: string; title: string; items: CostItem[]; idempotency_key: string; minutes?: number | null; extra?: Record<string, unknown> }) =>
    sendJson<CostJob>("/costs/jobs", "POST", body),
  job: (id: number) => request<CostJob>(`/costs/jobs/${id}`),
  approve: (id: number, specHash: string, overBudgetAck: boolean) => sendJson<CostJob>(`/costs/jobs/${id}/approve`, "POST", { spec_hash: specHash, over_budget_ack: overBudgetAck }),
  reject: (id: number) => sendJson<CostJob>(`/costs/jobs/${id}/reject`, "POST", {}),
  finish: (id: number, status: "completed" | "failed" | "cancelled") => sendJson<CostJob>(`/costs/jobs/${id}/finish`, "POST", { status }),
  gpuStopped: (id: number, note: string) => sendJson<CostJob>(`/costs/jobs/${id}/gpu-stopped`, "POST", { note }),
  entries: (id: number) =>
    request<{ id: number; service: CostService; amount_usd: number; confirmed: boolean; note: string; attempt: number; gpu_seconds: number; input_tokens: number; output_tokens: number }[]>(`/costs/jobs/${id}/entries`),
  confirmEntry: (entryId: number, amountUsd: number, note: string) => sendJson<{ id: number }>(`/costs/entries/${entryId}`, "PUT", { amount_usd: amountUsd, note }),
  approvals: () =>
    request<{ id: number; job_id: number; decision: string; approval_type: string | null; estimated_total_cost: number; over_budget_amount: number; spent_month_at_decision: number; spent_total_at_decision: number; decided_at: string }[]>("/costs/approvals"),
};

function aiForm(payload: Record<string, unknown>, file: File | null, image: File | null, costJobId?: number): FormData {
  const form = new FormData();
  form.append("payload", JSON.stringify(payload));
  if (file) form.append("file", file);
  if (image) form.append("image", image);
  if (costJobId !== undefined) form.append("cost_job_id", String(costJobId));
  return form;
}

export const aiTasks = {
  estimate: (projectId: number, task: string, payload: Record<string, unknown>, file: File | null, image: File | null) =>
    request<{ input_tokens: number; cost_job: CostJob }>(`/projects/${projectId}/ai/${task}/estimate`, { method: "POST", body: aiForm(payload, file, image) }),
  run: (projectId: number, task: string, payload: Record<string, unknown>, costJobId: number, file: File | null, image: File | null) =>
    request<Record<string, unknown>>(`/projects/${projectId}/ai/${task}/run`, { method: "POST", body: aiForm(payload, file, image, costJobId) }),
};

export const genmedia = {
  status: () => request<{ key_configured: boolean; video_model: string; image_model: string }>("/genmedia/status"),
  estimate: (projectId: number, body: GenMediaIn) =>
    sendJson<{ cost: { usd: number }; model: string; publication: { level: string; state: string }; cost_job: CostJob }>(`/projects/${projectId}/genmedia/estimate`, "POST", body),
  generate: (projectId: number, body: GenMediaIn) => sendJson<GenMediaItem>(`/projects/${projectId}/genmedia/generate`, "POST", body),
  list: (projectId: number) => request<GenMediaItem[]>(`/projects/${projectId}/genmedia`),
  remove: (projectId: number, id: string) => request<void>(`/projects/${projectId}/genmedia/${id}`, { method: "DELETE" }),
};

export const runpod = {
  status: () => request<{ key_configured: boolean }>("/gpu/runpod/status"),
  gpus: () => request<RunPodGpu[]>("/gpu/runpod/gpus"),
  estimate: (projectId: number, body: { gpu_id: string; cloud: "secure" | "community"; frames: number; seconds_per_frame: number; settings_key: string }) =>
    sendJson<CostJob>(`/projects/${projectId}/gpu/runpod/estimate`, "POST", body),
  run: (projectId: number, renderId: number) => sendJson<GpuRun>(`/projects/${projectId}/gpu/runpod/run`, "POST", { render_id: renderId }),
  runs: (projectId: number) => request<GpuRun[]>(`/gpu/runs?project_id=${projectId}`),
  cancel: (runId: number) => sendJson<GpuRun>(`/gpu/runs/${runId}/cancel`, "POST", {}),
};

export const papers = {
  status: () => request<PaperStatus>("/papers/status"),
  /** 논문 보관함: 읽은 결과는 프로젝트 · 모드와 상관없이 다시 쓴다(무료). */
  library: () => request<LibraryPaper[]>("/papers/library"),
  /** 보관한 논문 원본을 다시 파일로. */
  source: async (paper: { sha256: string; file: string }) => new File([(await binary(`/papers/library/${paper.sha256}/source.pdf`)).buffer], paper.file || "paper.pdf", { type: "application/pdf" }),
  read: (sha256: string, readId: string) => request<PaperRead>(`/papers/library/${sha256}/reads/${readId}`),
  estimate: (projectId: number, file: File, focus: string) =>
    request<PaperEstimate>(`/projects/${projectId}/papers/estimate`, { method: "POST", body: paperForm(file, focus) }),
  extract: (projectId: number, file: File, focus: string, costJobId: number) => {
    const form = paperForm(file, focus);
    form.append("cost_job_id", String(costJobId));
    return request<PaperResult>(`/projects/${projectId}/papers/extract`, { method: "POST", body: form });
  },
};

/** 논문에 묻기: 색인(무료, 이 컴퓨터) → 견적(비용 작업) → 승인 → 묻기. */
export const rag = {
  index: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<RagIndex>("/papers/rag/index", { method: "POST", body: form });
  },
  estimate: (projectId: number, sha256: string, question: string) => {
    const form = new FormData();
    form.append("question", question);
    return request<{ input_tokens: number; cost_job: CostJob }>(`/projects/${projectId}/papers/${sha256}/ask/estimate`, { method: "POST", body: form });
  },
  ask: (projectId: number, sha256: string, question: string, costJobId: number) => {
    const form = new FormData();
    form.append("question", question);
    form.append("cost_job_id", String(costJobId));
    return request<RagAnswer>(`/projects/${projectId}/papers/${sha256}/ask`, { method: "POST", body: form });
  },
};

export const storyboard = {
  examples: () => request<StoryboardExample[]>("/storyboard/examples"),
  preview: (board: Storyboard) =>
    sendJson<{ duration: number; objects: number; warnings: { code: string; params: Record<string, unknown> }[] }>("/storyboard/preview", "POST", { storyboard: board }),
  project: (board: Storyboard, projectId: number | null) =>
    sendJson<{ project_id: number; duration: number }>("/storyboard/project", "POST", { storyboard: board, project_id: projectId }),
};

export const finalCut = {
  status: (projectId: number) => request<FinalStatus>(`/projects/${projectId}/final`),
  importZip: (projectId: number, renderId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    form.append("render_id", String(renderId));
    return request<{ imported: number; first: number; last: number }>(`/projects/${projectId}/final/import`, { method: "POST", body: form });
  },
  encode: (projectId: number) => request<{ size: number; encoding: string }>(`/projects/${projectId}/final/encode`, { method: "POST" }),
  clear: (projectId: number) => request<void>(`/projects/${projectId}/final`, { method: "DELETE" }),
};

export type CameraMove = "scale_zoom_in" | "pull_back_reveal" | "orbit_left" | "orbit_right" | "crane_over" | "push_hold_pull" | "tracking_turn" | "arc_tilt";
export interface CinematicClip { index: number; seconds: number; title: string; still_time: number; move: CameraMove; prompt: string; edited: boolean }
export type MusicMood = "ambient" | "space_drone" | "nebula" | "warm_pad" | "tension" | "quiet";
export interface CinematicOptions { label: boolean; titles: boolean; transition: "fade" | "cut"; music?: MusicMood | null; sfx?: boolean }
export interface CinematicRunState {
  id: string;
  state: "generating" | "assembling" | "regenerating" | "done" | "failed";
  done: number;
  total: number;
  cost_so_far: number;
  message: string;
  media_id: string | null;
  resolution: string;
  options?: CinematicOptions;
  clips?: (CinematicClip & { subtitle: string; ready: boolean })[];
}
type Res = "720p" | "1080p" | "4k";

/** 시네마틱 AI 영상: 장면마다 Blender 참고 그림 + Gemini 영상 토막(카메라 연출) → 이어 붙이기. 토막은 보관해서 다시 이어 붙이기는 무료. */
export const cinematic = {
  estimate: (projectId: number, storyboard: Storyboard | null, resolution: Res, prompts: string[] | null = null) =>
    sendJson<{ clips: CinematicClip[]; cost: { usd: number; seconds: number }; look: Look; cost_job: CostJob }>(`/projects/${projectId}/cinematic/estimate`, "POST", { storyboard, resolution, prompts }),
  run: (projectId: number, storyboard: Storyboard | null, resolution: Res, costJobId: number, stills: number[], prompts: string[] | null, options: CinematicOptions) =>
    sendJson<CinematicRunState>(`/projects/${projectId}/cinematic/run`, "POST", { storyboard, resolution, cost_job_id: costJobId, stills, prompts, options }),
  runs: (projectId: number) => request<CinematicRunState[]>(`/projects/${projectId}/cinematic/runs`),
  reassemble: (projectId: number, runId: string, options: CinematicOptions) =>
    sendJson<CinematicRunState>(`/projects/${projectId}/cinematic/runs/${runId}/assemble`, "POST", options),
  clipEstimate: (projectId: number, runId: string, index: number, prompt: string | null) =>
    sendJson<{ clip: CinematicClip; cost: { usd: number }; cost_job: CostJob }>(`/projects/${projectId}/cinematic/runs/${runId}/clips/${index}/estimate`, "POST", { prompt }),
  clipRegenerate: (projectId: number, runId: string, index: number, prompt: string | null, costJobId: number) =>
    sendJson<CinematicRunState>(`/projects/${projectId}/cinematic/runs/${runId}/clips/${index}/regenerate`, "POST", { prompt, cost_job_id: costJobId }),
  videoUrl: (projectId: number, mediaId: string) => url(`/projects/${projectId}/genmedia/${mediaId}/file`),
};

/** 데이터 시각화: 표(원본 보존) · 그래프 데이터 · 내보내기. */
export const tables = {
  list: (projectId: number) => request<TableMeta[]>(`/projects/${projectId}/tables`),
  get: (projectId: number, tableId: string) => request<TableMeta>(`/projects/${projectId}/tables/${tableId}`),
  upload: (projectId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<TableMeta>(`/projects/${projectId}/tables`, { method: "POST", body: form });
  },
  remove: (projectId: number, tableId: string) => request<void>(`/projects/${projectId}/tables/${tableId}`, { method: "DELETE" }),
};

export const charts = {
  data: (projectId: number, spec: ChartSpec) => sendJson<ChartData>(`/projects/${projectId}/charts/data`, "POST", spec),
  exportUrl: (projectId: number, format: "png" | "svg" | "pdf") => url(`/projects/${projectId}/charts/export?format=${format}`),
  videoUrl: (projectId: number) => url(`/projects/${projectId}/charts/video`),
};

/** 과학 시뮬레이션: 계산 모델 · 조건 확인 · 실행(무료, 이 컴퓨터) · 결과 · 검증. */
export const simStudio = {
  models: () => request<SimModel[]>("/simulation/models"),
  check: (projectId: number, model: string, params: Record<string, unknown>) =>
    sendJson<{ params: Record<string, number | string>; plan: Record<string, unknown> & { warnings: { code: string; params: Record<string, unknown> }[] } }>(`/projects/${projectId}/sims/check`, "POST", { model, params }),
  run: (projectId: number, model: string, params: Record<string, unknown>, label = "") => sendJson<SimRun>(`/projects/${projectId}/sims`, "POST", { model, params, label }),
  runs: (projectId: number) => request<SimRun[]>(`/projects/${projectId}/sims`),
  get: (projectId: number, runId: string) => request<SimRun>(`/projects/${projectId}/sims/${runId}`),
  frame: (projectId: number, runId: string, index: number) => request<SimFrame>(`/projects/${projectId}/sims/${runId}/frame/${index}`),
  csvUrl: (projectId: number, runId: string) => url(`/projects/${projectId}/sims/${runId}/csv`),
  videoUrl: (projectId: number, runId: string) => url(`/projects/${projectId}/sims/${runId}/video`),
  remove: (projectId: number, runId: string) => request<void>(`/projects/${projectId}/sims/${runId}`, { method: "DELETE" }),
};

export const renders = {
  start: (projectId: number, settings: RenderSettings) => sendJson<{ render: Render; job: Job }>(`/projects/${projectId}/renders`, "POST", { settings }),
  list: (projectId?: number) => request<Render[]>(projectId ? `/renders?project_id=${projectId}` : "/renders"),
  get: (id: number) => request<Render>(`/renders/${id}`),
  remove: (id: number) => request<void>(`/renders/${id}`, { method: "DELETE" }),
  gpus: () => request<GpuReport>("/render/gpus"),
  fileUrl: (id: number, name: string) => url(`/renders/${id}/files/${encodeURIComponent(name)}`),
};

export const figures = {
  all: () => request<FigureInfo[]>("/figures"),
  list: (projectId: number) => request<FigureInfo[]>(`/projects/${projectId}/figures`),
  create: (projectId: number, name: string) => sendJson<FigureInfo>(`/projects/${projectId}/figures`, "POST", { name }),
  get: (id: number) => request<FigureInfo>(`/figures/${id}`),
  save: (id: number, name: string, spec: FigureSpec) => sendJson<FigureInfo>(`/figures/${id}`, "PUT", { name, spec }),
  remove: (id: number) => request<void>(`/figures/${id}`, { method: "DELETE" }),
  preview: (id: number) => sendJson<FigurePreview>(`/figures/${id}/preview`, "POST", {}),
  exportUrl: (id: number, format: "png" | "tiff" | "svg" | "pdf") => url(`/figures/${id}/export?format=${format}`),
  assets: (projectId: number) => request<FigureAsset[]>(`/projects/${projectId}/figure-assets`),
  upload: (projectId: number, file: File) => upload<FigureAsset>(`/projects/${projectId}/figure-assets`, file),
};

export type VectorSource = { sha256: string; kind: "pdf" | "svg"; filename: string; pages: { width: number; height: number }[] };
export type VectorRegion = { x: number; y: number; w: number; h: number };
export type VectorImport = { doc: ImageDoc; shapes: number; texts: number; images: number; points: number; traced: number; skipped: number; truncated: number };
/** 논문에서 찾은 그림 자리. label 은 "Fig. 3" 처럼 설명 글에서 읽은 이름(없으면 빈 글). */
export type FoundFigure = VectorRegion & { page: number; label: string; caption: boolean };

/** 논문 그림(PDF · SVG) 가져오기: 선 · 도형 · 글자를 고칠 수 있는 레이어로. */
export const vectorSources = {
  upload: (projectId: number, file: File) => upload<VectorSource>(`/projects/${projectId}/vector-sources`, file),
  figures: (projectId: number, sha256: string) => request<FoundFigure[]>(`/projects/${projectId}/vector-sources/${sha256}/figures`),
  pageUrl: (projectId: number, sha256: string, index: number, size: number) => url(`/projects/${projectId}/vector-sources/${sha256}/pages/${index}.png?size=${size}`),
  /** 가져온 영역의 원본 모습. */
  regionUrl: (projectId: number, sha256: string, page: number, region: number[] | null, width: number) => {
    const [x, y, w, h] = region ?? [0, 0, 1, 1];
    return url(`/projects/${projectId}/vector-sources/${sha256}/region.png?page=${page}&x=${x}&y=${y}&w=${w}&h=${h}&width=${Math.round(width)}`);
  },
  importShapes: (projectId: number, sha256: string, name: string, page: number, region: VectorRegion | null) =>
    sendJson<VectorImport>(`/projects/${projectId}/vector-sources/${sha256}/import`, "POST", { name, page, region }),
};

/** 편집기에 놓인 그림 조각(사진 · 점이 많은 부분)의 픽셀. */
export const layerImages = {
  url: (projectId: number, sha256: string) => url(`/projects/${projectId}/layer-images/${sha256}`),
  /** 사진 한 장에 든 여러 칸을 흰 틈에서 나눈 조각들(자리는 사진에 대한 비율). */
  split: (projectId: number, sha256: string) => sendJson<{ src: string; x: number; y: number; w: number; h: number }[]>(`/projects/${projectId}/layer-images/${sha256}/split`, "POST", {}),
  /** 한 장으로 붙은 모식도를 물체 · 화살표 · 글자 줄로(AI 없음, 자리와 길이는 사진에 대한 비율). */
  takeApart: (projectId: number, sha256: string) => sendJson<TakenApart>(`/projects/${projectId}/layer-images/${sha256}/take-apart`, "POST", {}),
};

/** 그림 파일 편집(원본 + 편집 목록). 원본은 figures.upload 로 올린 이미지. */
/** 읽은 논문의 내용으로 그린 그림(AI 호출 없음). */
export const paperFigures = {
  previewUrl: (sha256: string, readId: string) => url(`/papers/library/${sha256}/reads/${readId}/figure.png`),
  create: (sha256: string, readId: string, projectId: number) =>
    sendJson<ImageDoc>(`/papers/library/${sha256}/reads/${readId}/figure`, "POST", { project_id: projectId }),
  choices: (paper: { sha256: string; read_id: string }) => request<SceneChoices>(`/papers/library/${paper.sha256}/reads/${paper.read_id}/scene-choices`),
  drawArt: (paper: { sha256: string; read_id: string }, art: SceneArt) =>
    sendJson<{ layers: Layer[]; anchor: string }>(`/papers/library/${paper.sha256}/reads/${paper.read_id}/scene-art`, "POST", art),
};

export const imageDocs = {
  all: () => request<ImageDoc[]>("/image-docs"),
  create: (projectId: number, name: string, assetId: number) => sendJson<ImageDoc>(`/projects/${projectId}/image-docs`, "POST", { name, asset_id: assetId }),
  get: (id: number) => request<ImageDoc>(`/image-docs/${id}`),
  save: (id: number, name: string, spec: ImageEditSpec) => sendJson<ImageDoc>(`/image-docs/${id}`, "PUT", { name, spec }),
  remove: (id: number) => request<void>(`/image-docs/${id}`, { method: "DELETE" }),
  source: (id: number) => binary(`/image-docs/${id}/source`),
  exportUrl: (id: number, format: "png" | "tiff" | "svg" | "pdf" | "json") => url(`/image-docs/${id}/export?format=${format}`),
};

export const publication = {
  venues: () => request<VenueCatalog>("/publication/venues"),
  check: (value: Publication, used: AiFeature[] = []) => sendJson<PublicationCheck>("/publication/check", "POST", { publication: value, used }),
};

export const chiral = {
  catalog: () => request<ChiralCatalog>("/chiral/catalog"),
  build: (structure: ChiralStructure) => sendJson<ChiralBuild>("/chiral/build", "POST", { structure }),
};

export const simulations = {
  engine: (refresh = false) => request<SimulationEngine>(`/simulations/engine${refresh ? "?refresh=true" : ""}`),
  plan: (params: CavityParams) => sendJson<SimulationPlan>("/simulations/plan", "POST", { kind: "cavity", params }),
  start: (projectId: number, params: CavityParams) => sendJson<{ simulation: Simulation; job: Job }>(`/projects/${projectId}/simulations`, "POST", { kind: "cavity", params }),
  list: (projectId: number) => request<Simulation[]>(`/simulations?project_id=${projectId}`),
  get: (id: number) => request<Simulation>(`/simulations/${id}`),
};
