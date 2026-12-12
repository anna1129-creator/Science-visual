export type Vec3 = [number, number, number];

export interface Transform {
  position: Vec3;
  rotation: Vec3;
  scale: Vec3;
}

export type MeasuredMetal = "Au" | "Ag" | "Pd" | "Pt";

export interface Material {
  base_color: string;
  roughness: number;
  metalness: number;
  /** 렌더에서 이 금속의 측정 굴절률(n, k)로 그린다. 화면은 base_color. */
  measured_metal?: MeasuredMetal | null;
}

export type ShapeKind = "box" | "sphere" | "plane" | "helix" | "chiral" | "tube";
export type Handedness = "right" | "left";

export type ChiralModel = "particle_helix" | "helicoid" | "nanocrystal" | "rod_stack" | "gammadion" | "helix_array" | "ciss_device" | "cpl_beam" | "composed";
export type ChiralValue = number | string | boolean;

/** 카이랄 구조 설정(서버 app/chiral/schemas.py). 길이 nm, 각도 도. 칸은 모양마다 달라 catalog 로 읽는다. */
export type ChiralStructure = { model: ChiralModel } & Record<string, ChiralValue>;

export type StructureBasis = "stated_in_text" | "measured_from_figure" | "assumed" | "user";
export type PartFinish = "metal" | "glass" | "glossy" | "matte";

/** 조립 구조의 값 하나. 부품의 길이 칸은 이 이름을 쓴 식이라 값을 바꾸면 모양이 따라 바뀐다. */
export interface ComposedValue {
  name: string;
  label: string;
  value: number;
  unit: "nm" | "deg" | "count" | "ratio";
  basis: StructureBasis;
  page: number | null;
  quote: string;
  note: string;
  verified: boolean | null;
}

/** 조립 구조의 부품. 모양 칸(solid · cuts …)은 서버 app/composed/schema.py 와 같고, 화면은 그대로 옮기기만 한다. */
export interface ComposedPart {
  id: string;
  label: string;
  material: string;
  color: string | null;
  finish: PartFinish | null;
  opacity: number;
  quote: string;
  page: number | null;
  verified: boolean | null;
  [shape: string]: unknown;
}

/** 부품 조립 구조: 정해진 모형이 아니라 논문에서 읽은 값 · 부품으로 만든 구조. */
export interface ComposedStructure {
  model: "composed";
  handedness: Handedness;
  name: string;
  values: ComposedValue[];
  parts: ComposedPart[];
  show: string[] | null;
  resolution: number;
}

/** 값 하나의 출처. value 는 그 출처가 말하는 값. */
export interface ChiralSource {
  kind: "preset" | "paper" | "estimate" | "user" | "unstated";
  value?: ChiralValue | null;
  label?: string | null;
  page?: number | null;
  quote?: string | null;
  note?: string | null;
}

export interface ChiralField {
  name: string;
  type: "number" | "integer" | "choice" | "boolean";
  default: ChiralValue;
  unit: string | null;
  min?: number;
  max?: number;
  exclusive_min?: number;
  exclusive_max?: number;
  choices?: string[];
}

export interface ChiralModelInfo {
  model: ChiralModel;
  hand_field: string;
  hand_values: [string, string];
  conceptual: boolean;
  approximate: boolean;
  fields: ChiralField[];
  defaults: ChiralStructure;
}

export interface ChiralPreset {
  id: string;
  model: ChiralModel;
  reference: string;
  structure: ChiralStructure;
  sources: Record<string, ChiralSource>;
  unstated: string[];
  notes: { page: number; label: string; quote: string }[];
}

export interface ChiralCatalog {
  version: number;
  models: ChiralModelInfo[];
  presets: ChiralPreset[];
  roles: Record<string, { color: string | null; opacity: number }>;
  composed_examples?: { id: string; structure: ComposedStructure }[];
}

export interface ChiralIssue {
  level: "error" | "warning" | "info";
  code: string;
  params: Record<string, unknown>;
}

export interface ChiralBuildPart {
  role: string;
  color: string | null;
  opacity: number;
  /** 조립 구조의 부품일 때만. */
  label?: string;
  finish?: PartFinish;
  vertices: number;
  triangles: number;
  positions: string;
  indices: string;
}

export interface ChiralBuild {
  unit: "nm";
  parts: ChiralBuildPart[];
  bounds: number[] | null;
  issues: ChiralIssue[];
  derived: { name: string; label?: string; value: number; unit: string | null }[];
  measured_handedness: Handedness | null;
  method: string;
}

/** 나선. 축은 물체의 +Y, 높이 가운데가 원점(서버 scene.Helix 와 같다). */
export interface Helix {
  handedness: Handedness;
  turns: number;
  radius: number;
  pitch: number;
  tube_radius: number;
}

export interface Shape {
  kind: ShapeKind;
  size: Vec3;
  helix?: Helix | null;
  chiral?: ChiralStructure | null;
  /** 화면에 직접 그린 선 → 관(물체 좌표). */
  tube?: { points: Vec3[]; radius: number; smooth: boolean; closed: boolean } | null;
  sources?: Record<string, ChiralSource>;
}

export const COLOR_MAPS = ["viridis", "plasma", "inferno", "cividis", "coolwarm", "grayscale"] as const;
export type ColorMapName = (typeof COLOR_MAPS)[number];

export interface ColorRange {
  mode: "auto" | "custom";
  min: number | null;
  max: number | null;
}

export type Component = number | "magnitude" | null;

export interface DataBinding {
  dataset_id: number;
  variable: string | null;
  component: Component;
  color_map: ColorMapName;
  range: ColorRange;
  point_size: number;
  series_id: number | null;
  time_index: number;
  line_width: number;
  glyph_scale: number;
}

export type SeedSpec =
  | { kind: "sphere"; center: Vec3; radius: number; count: number }
  | { kind: "line"; start: Vec3; end: Vec3; count: number };

export type ProcessingStep =
  | { op: "threshold"; variable: string; component: Component; lower: number; upper: number }
  | { op: "calculator"; name: string; association: "point" | "cell"; expression: string }
  | { op: "resample"; dimensions: Vec3 }
  | { op: "cell_to_point" };

type Piped = { pipeline?: ProcessingStep[] };

export type AnalysisParams = Piped &
  (
    | { kind: "threshold"; variable: string; component: Component; lower: number; upper: number }
    | { kind: "contour"; variable: string; component: Component; values: number[] }
    | { kind: "slice"; origin: Vec3; normal: Vec3 }
    | {
        kind: "streamlines";
        vector: string;
        seed: SeedSpec;
        direction: "forward" | "backward" | "both";
        integrator: "rk2" | "rk4" | "rk45";
        max_length: number | null;
      }
    | { kind: "glyphs"; vector: string; max_count: number }
    | { kind: "volume"; variable: string; component: Component }
    | { kind: "surface" }
  );

export type AnalysisKind = AnalysisParams["kind"];
export const ANALYSIS_KINDS: AnalysisKind[] = ["threshold", "contour", "slice", "streamlines", "glyphs", "volume", "surface"];

export interface Analysis {
  dataset_id: number;
  params: AnalysisParams;
}

export interface LightProps {
  kind: "ambient" | "directional";
  intensity: number;
  color: string;
}

export type ObjectType = "group" | "geometry" | "dataset" | "light" | "analysis";

export interface SceneObject {
  id: string;
  name: string;
  type: ObjectType;
  parent_id: string | null;
  visible: boolean;
  locked: boolean;
  transform: Transform;
  opacity: number;
  wireframe: boolean;
  material: Material;
  shape: Shape | null;
  data: DataBinding | null;
  light: LightProps | null;
  analysis: Analysis | null;
  source_node?: string | null;
  /** 미리 보기 전용(저장 안 함): 그 시각의 자라나기 반지름. */
  preview_grow?: number | null;
}

export type GraphNodeType =
  | "dataset"
  | "parameter"
  | "threshold"
  | "calculator"
  | "resample"
  | "cell_to_point"
  | "surface"
  | "volume"
  | "streamlines"
  | "glyphs"
  | "contour"
  | "slice"
  | "scene_output"
  | "group";

export interface GraphNode {
  id: string;
  type: GraphNodeType;
  name: string;
  position: [number, number];
  parent_id: string | null;
  params: Record<string, unknown>;
}

export interface GraphEdge {
  id: string;
  source: string;
  source_handle: string;
  target: string;
  target_handle: string;
}

export interface Graph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export type Axis = "x" | "y" | "z";

export type DocLook = "doc_ink" | "doc_slate" | "doc_ember" | "doc_moon";
export type Look = "scientific" | "studio" | "bright" | "cinematic" | DocLook;

export interface SceneView {
  grid: boolean;
  axes: boolean;
  up_axis: "y" | "z";
  background: string;
  /** 렌더 창이 처음 고를 연출 틀(영상 방향). */
  look?: Look | null;
}

/** 영상 효과(보기용). 서버 app/projects/scene.py Effects 와 같다. */
export interface Effects {
  scale_bar: boolean;
  fade_cuts: boolean;
  fade_seconds: number;
  dust: boolean;
  dust_count: number;
  light_sweep: boolean;
  sweep_degrees: number;
  /** 시네마틱 광택 바닥(없으면 켜짐). */
  floor?: boolean;
}

export interface Section {
  enabled: boolean;
  axis: Axis;
  position: number;
  flip: boolean;
}

export interface CameraState {
  position: Vec3;
  target: Vec3;
  fov: number;
}

export interface CameraKey {
  time: number;
  position: Vec3;
  target: Vec3;
  fov: number;
}

export interface ObjectKey {
  time: number;
  position: Vec3;
  rotation: Vec3;
  scale: Vec3;
  opacity: number;
  visible: boolean;
}

export interface RangeKey {
  time: number;
  min: number;
  max: number;
}

/** 자라나기 키: 물체 원점 중심 구(반지름) 안만 보인다(주형 안에서 차오르는 성장). */
export interface GrowKey {
  time: number;
  radius: number;
}

/** 일정한 속도로 돌기(키와 따로 더함). 서버 scene.py Spin 과 같다. */
export interface Spin {
  axis: 0 | 1 | 2;
  deg_per_s: number;
  start: number;
  end: number | null;
}

export interface ObjectTrack {
  object_id: string;
  transform: ObjectKey[];
  color_range: RangeKey[];
  grow?: GrowKey[];
  spin?: Spin | null;
}

/** 시뮬레이션 시간 맞추기: 애니메이션 1초에 데이터 몇 단계(단계 사이는 보간하지 않음). */
export interface DataTime {
  enabled: boolean;
  steps_per_second: number;
  start_step: number;
  loop: boolean;
}

export interface ParticleSetting {
  object_id: string;
  per_line: number;
  time_scale: number;
  size: number;
}

export type Interpolation = "linear" | "smooth" | "spline";

/** 렌더에 쓸 수 있는 GPU(서버가 Blender 로 찾음). auto = 자동 장치가 고를 종류(없으면 CPU). */
export interface GpuReport {
  blender: boolean;
  available: Record<string, string[]>;
  auto: string | null;
  names: string[];
  error?: string;
}

/** 논문 읽기(Claude API) 상태. 키 값은 보내지 않고 있는지만. */
export interface PaperStatus {
  key_configured: boolean;
  model: string;
  priced: boolean;
}

export interface PaperEstimate {
  model: string;
  pages: number;
  input_tokens: number;
  max_output_tokens: number;
  max_cost_usd: number | null;
  cost_job: CostJob;
  /** 이 논문을 이미 읽었으면 그 요약(보관함에서 무료로 다시 씀). */
  previous_read?: PaperReadSummary | null;
  sha256?: string;
}

/** 논문 보관함의 읽기 요약(모든 프로젝트 · 모드 공통). kind: structure = 3D 구조 값 · 줄거리. */
export interface PaperReadSummary {
  id: string;
  kind: string;
  created_at: string;
  project_id: number;
  model: string | null;
  provider: string;
  cost_usd: number | null;
  focus: string;
  prompt_version: string | null;
  values_count: number;
  verified_count: number;
  /** 논문에서 읽었지만 만들 수 없어서 뺀 값 · 부품(예전 읽기에는 없다). */
  structure_notes?: { code: string; name: string; problem: string }[] | null;
}

export interface LibraryPaper {
  sha256: string;
  file: string;
  title: string;
  pages: number;
  first_seen: string;
  /** 원본 PDF 도 보관되어 있는지(실린 그림 열기 · 다시 읽기를 바로 할 수 있다). */
  has_source?: boolean;
  reads: PaperReadSummary[];
}

export interface PaperRead extends PaperReadSummary {
  result: Pick<PaperResult, "values" | "steps" | "storyboard" | "storyboard_error" | "storyboard_quotes" | "usage" | "model">;
}

export interface PaperValue {
  field: string;
  value: number | null;
  unit: string;
  basis: "stated_in_text" | "measured_from_figure" | "not_reported";
  page: number | null;
  figure: string;
  quote: string;
  note: string;
  verified: boolean;
  verified_page: number | null;
}

export interface PaperStep {
  order: number;
  name: string;
  conditions: string;
  page: number | null;
  quote: string;
  verified: boolean;
  verified_page: number | null;
}

export interface PaperResult {
  values: PaperValue[];
  steps: PaperStep[];
  summary: string;
  model: string;
  usage: { input_tokens: number; output_tokens: number; cost_usd: number | null };
  disclosure: string[];
  storyboard: Storyboard | null;
  storyboard_error: string | null;
  storyboard_quotes: { name: string; basis: string; verified: boolean; verified_page: number | null }[];
  cost_job?: CostJob;
  /** 보관함에 저장된 이 읽기의 요약. */
  read?: PaperReadSummary;
}

/** 최종 영상(GPU 결과 모음) 상태. missing 은 빠진 프레임 번호 구간 [처음, 끝]. */
export interface FinalStatus {
  fps: number | null;
  width: number | null;
  height: number | null;
  count: number;
  expected: number | null;
  missing: [number, number][];
  video: { size: number } | null;
}

/** 비용(USD). 서버 app/costs 와 같다. */
export type CostService = "blender_gpu" | "cloud_gpu_instance" | "llm_api" | "video_api" | "image_api" | "upscale" | "storage_transfer" | "other";

export interface CostReason {
  code: "job_limit" | "monthly_limit" | "llm_budget" | "gpu_budget";
  limit: number;
  over: number;
}

export interface CostChecks {
  spent_total: number;
  spent_month: number;
  reserved: number;
  job_limit: number;
  monthly_limit: number;
  month_after: number;
  total_after: number;
  month_remaining: number;
  reasons: CostReason[];
  over_budget_amount: number;
}

export interface CostItem {
  service: CostService;
  provider?: string;
  model?: string;
  input_tokens?: number;
  output_tokens?: number;
  output_is_upper_bound?: boolean;
  gpu_type?: string;
  hours?: number;
  startup_minutes?: number;
  amount_usd?: number;
  unit_input?: number;
  unit_output?: number;
  usd_per_hour?: number;
  price_source?: string;
  margin?: number;
  usd?: number;
}

export interface CostJob {
  id: number;
  project_id: number | null;
  kind: string;
  title: string;
  job_status: "estimated" | "approved" | "running" | "completed" | "failed" | "cancelled" | "rejected";
  approval_status: string;
  approval_type: "normal" | "over_budget" | null;
  approved_at: string | null;
  created_at: string;
  completed_at: string | null;
  spec_hash: string;
  items: CostItem[];
  estimated: Partial<Record<CostService, number>>;
  estimated_total_cost: number;
  approved_total_cost: number | null;
  actual: Partial<Record<CostService, number>>;
  actual_total_cost: number;
  difference: number | null;
  over_budget_amount: number;
  over_budget_reasons: CostReason[];
  gpu_type: string | null;
  gpu_runtime_seconds: number;
  llm_model: string | null;
  api_provider: string | null;
  estimated_input_tokens: number;
  estimated_output_tokens: number;
  actual_input_tokens: number;
  actual_output_tokens: number;
  estimated_minutes: number | null;
  gpu_stopped_at: string | null;
  gpu_stop_note: string | null;
  checks: CostChecks | null;
}

export interface GpuRate {
  name: string;
  usd_per_hour: number;
  seconds_per_frame?: number | null;
  source?: string;
}

export interface CostSettings {
  job_limit_usd: number;
  monthly_limit_usd: number;
  llm_monthly_budget_usd: number | null;
  gpu_monthly_budget_usd: number | null;
  gpu_auto_shutdown: boolean;
  timezone: string;
  estimate_margin: number;
  gpu_rates: GpuRate[];
  llm_prices: Record<string, { input: number; output: number; source?: string; checked?: string }>;
}

export interface CostSummary {
  total: number;
  month: number;
  reserved: number;
  monthly_limit: number;
  job_limit: number;
  month_remaining: number;
  gpu_hours: number;
  llm_total: number;
  gpu_total: number;
  ai_api_total: number;
  unconfirmed: number;
  by_service: Record<CostService, number>;
  by_service_month: Record<CostService, number>;
  timezone: string;
  recent: CostJob[];
}

export interface CostSnapshot {
  total: number;
  month: number;
  reserved: number;
  monthly_limit: number;
  job_limit: number;
}

export interface GenMediaIn {
  kind: "video" | "image";
  prompt: string;
  seconds: number;
  resolution: "360p" | "720p" | "1080p" | "4k";
  aspect: "16:9" | "9:16" | "1:1";
  size: "0.5K" | "1K" | "2K" | "4K";
  cost_job_id?: number;
}

export interface GenMediaItem {
  id: string;
  kind: "video" | "image";
  prompt: string;
  model: string;
  cost_usd: number;
  created_at: string;
}

export interface RunPodGpu {
  id: string;
  name: string;
  memory: number | null;
  secure: number | null;
  community: number | null;
}

export interface GpuRun {
  id: number;
  render_id: number;
  state: "queued" | "starting" | "uploading" | "rendering" | "importing" | "done" | "failed" | "cancelled";
  message: string;
  frames_done: number;
  frames_total: number;
  cost_per_hr: number | null;
  uptime_seconds: number;
  cost_so_far: number;
  terminated_verified: boolean;
  gpu_id: string;
}

export type ShotKind = "intro" | "coat" | "etch_to_seed" | "grow_fill" | "remove_shell" | "compare_materials" | "compare_handedness"
  | "grow_stages" | "size_series" | "compare_variants" | "add_parts" | "remove_parts" | "show_parts" | "vary" | "note";
export type StageShape = "sphere" | "cube" | "octahedron" | "rhombic_dodecahedron" | "cuboctahedron" | "rod" | "final";
export interface Stage { shape: StageShape; size: number | null }
export interface Variant { label: string; handedness: "right" | "left" | null; material: StoryMetal | null; size: number | null }
export type StoryMetal = "Au" | "Ag" | "Pd" | "Pt";

/** 줄거리(서버 app/storyboard/schema.py 와 같다). */
export interface Shot {
  kind: ShotKind;
  duration: number;
  title: string;
  subtitle: string;
  metal: StoryMetal | null;
  metals: StoryMetal[];
  amount: number | null;
  stages?: Stage[];
  sizes?: number[];
  variants?: Variant[];
  parts?: string[];
  vary_name?: string;
  vary_values?: number[];
  page: number | null;
  quote: string;
}

export type VideoStyle = "structure" | "scientific" | "cinematic";

export interface Storyboard {
  style: VideoStyle;
  title: string;
  reference: string;
  subject: {
    model: "helicoid" | "particle_helix" | "rod_stack" | "gammadion" | "helix_array" | "composed";
    material: StoryMetal;
    handedness: "right" | "left";
    params: { name: string; value: number; basis: "stated_in_text" | "measured_from_figure" | "assumed"; page: number | null; quote: string }[];
    composed?: ComposedStructure | null;
  };
  shots: Shot[];
  note: string;
  /** 다큐 배경 틀(시네마틱 · AI 영상). 없으면 서버가 제목으로 정한다. */
  palette?: DocLook | null;
}

export interface StoryboardExample {
  id: string;
  storyboard: Storyboard;
}

export type CaptionPlace = "lower_left" | "lower_center" | "upper_left";

/** 자막 · 제목(보기 설정). 렌더 뒤 그림 위에 얹는다. */
export interface Caption {
  start: number;
  end: number;
  title: string;
  subtitle: string;
  place: CaptionPlace;
  /** false 면 화면 · 렌더에서 빠짐(글은 남음). */
  visible?: boolean;
}

/** 제작 모드 — 프로젝트 하나에 하나. */
export type StudioMode = "animation" | "molecular" | "dataviz" | "simulation";

export interface Animation {
  duration: number;
  fps: number;
  interpolation: Interpolation;
  camera: CameraKey[];
  tracks: ObjectTrack[];
  data_time: DataTime;
  particles: ParticleSetting[];
  captions?: Caption[];
  /** 자막 전체 켜기 · 끄기(없으면 켜짐). */
  captions_on?: boolean;
  effects?: Effects;
  cuts?: number[];
  /** 장면 목록(영상 편집) — 적용하면 카메라 키 · 자막 · 장면 전환이 만들어진다. */
  shots?: import("@/features/studios/shots/shotCamera").ShotPlan[];
}

export interface Scene {
  version: 1;
  mode?: StudioMode | null;
  /** 데이터 시각화 스튜디오의 그래프 사양(features/studios/dataviz/chartTypes.ts). */
  charts?: import("@/features/studios/dataviz/chartTypes").ChartSpec[];
  objects: SceneObject[];
  view: SceneView;
  section: Section;
  camera: CameraState | null;
  graph: Graph;
  animation: Animation;
  publication?: Publication;
}

export type AiFeature = "ai_illustration" | "ai_video" | "ai_cover" | "ai_graphical_abstract" | "ai_processing" | "ai_text_assist";
export type PolicyLevel = "allowed" | "disclosure" | "permission" | "prohibited" | "unknown";
export type PolicyVerification = "official" | "official_partial" | "secondary" | "not_accessed" | "user";

/** 기능 하나를 이 제출처 · 이 규정 판에서 쓰겠다는 확인(서버 app/publication/schemas.py). */
export interface Approval {
  feature: AiFeature;
  venue: string | null;
  level: PolicyLevel;
  policy: string;
  read: boolean;
  checked_rules: boolean;
  written_permission: boolean;
  note: string | null;
  approved_at: string;
}

export interface CustomVenue {
  name: string;
  url: string | null;
  disclosure: string | null;
  levels: Partial<Record<AiFeature, PolicyLevel>>;
}

/** 제출처(null = 미정)와 허용 기록. */
export interface Publication {
  venue: string | null;
  custom: CustomVenue | null;
  approvals: Approval[];
}

export interface VenueQuote {
  features: AiFeature[];
  status: "official" | "secondary";
  url: string;
  text: string;
}

export interface VenuePolicy {
  id?: string;
  name: string;
  publisher: string | null;
  verification: PolicyVerification;
  url: string | null;
  levels: Record<AiFeature, PolicyLevel>;
  quotes: VenueQuote[];
  disclosure: string;
  note: string | null;
}

export interface VenueCatalog {
  policy_version: string;
  features: AiFeature[];
  levels: PolicyLevel[];
  verification: PolicyVerification[];
  app_rules: string[];
  undecided: VenuePolicy;
  venues: VenuePolicy[];
}

export interface FeatureState {
  feature: AiFeature;
  level: PolicyLevel;
  state: "open" | "confirmed" | "locked";
  requires: "read" | "checked_rules" | "written_permission";
  approval: Approval | null;
  venue: string | null;
  policy: string;
}

export interface PublicationCheck {
  venue: string | null;
  policy: string;
  entry: VenuePolicy;
  features: FeatureState[];
  disclosures: { feature: AiFeature; text: string; where: string | null }[];
}

export interface RenderSettings {
  resolution: "1080p" | "2k" | "4k" | "custom";
  width: number;
  height: number;
  output: "mp4" | "png" | "tiff";
  still: boolean;
  time: number;
  fps: number | null;
  duration: number | null;
  samples: number;
  shading: "lit" | "flat";
  shadows: "none" | "hard" | "soft";
  anti_aliasing: "off" | "standard" | "high";
  denoise: boolean;
  transparent: boolean;
  projection: "perspective" | "orthographic";
  engine: "cycles" | "eevee";
  device: "auto" | "cpu" | "cuda" | "optix";
  target: "local" | "cloud_package";
  look: Look;
  captions: boolean;
  profile: "custom" | "preview" | "final";
  /** ai_reference: AI 영상 참고 그림(정지 그림만, PREVIEW 표시 · 제출처 확인 없음). */
  purpose?: "output" | "ai_reference";
  start: number;
  cost_job_id?: number | null;
}

export interface RenderOutput {
  kind: "video" | "frames" | "image" | "package";
  filename: string;
  size: number;
}

export interface RenderColorbar {
  object_id: string;
  object: string;
  variable: string;
  component: number | "magnitude" | null;
  unit: string | null;
  colormap: ColorMapName;
  range: [number, number];
  range_mode: "auto" | "custom";
}

/** 렌더 측정: 쓴 엔진 · 장치, 프레임당 시간(첫 프레임은 따로), Blender 가 알린 최대 메모리. */
export interface RenderStats {
  engine: "cycles" | "eevee";
  device: "CPU" | "CUDA" | "OPTIX" | "GPU_OPENGL" | null;
  devices: string[];
  frame_seconds: { count: number; first: number; rest_mean: number | null; max: number; total: number } | null;
  peak_memory_mb: number | null;
  peak_memory_source: string;
}

export interface Render {
  id: number;
  project_id: number;
  job_id: number | null;
  status: "processing" | "ready" | "failed" | "cancelled";
  settings: RenderSettings;
  scene_revision: number;
  report: {
    frames: number;
    width: number;
    height: number;
    fps: number;
    pieces: number;
    triangles: number;
    pixel_size: number;
    warnings: { code: string; params: Record<string, unknown> }[];
    encoding?: string;
    projection?: "perspective" | "orthographic";
    length_unit?: string | null;
    colorbars?: RenderColorbar[];
    render_stats?: RenderStats;
    cloud?: { files: string[]; command: string };
  } | null;
  outputs: RenderOutput[];
  error: { code: string; params: Record<string, unknown> } | null;
  created_at: string;
  finished_at: string | null;
}

export interface ProjectSummary {
  id: number;
  name: string;
  description: string;
  scene_revision: number;
  created_at: string;
  updated_at: string;
  dataset_count: number;
  object_count: number;
  /** 장면에 적힌 모드, 없으면 서버가 내용으로 짐작(모르면 null). */
  mode?: StudioMode | null;
}

export interface Project extends ProjectSummary {
  scene: Scene;
}

export interface VersionSummary {
  id: number;
  number: number;
  label: string;
  kind: "manual" | "restore" | "backup" | "duplicate" | "import";
  scene_revision: number;
  created_at: string;
  object_count: number;
}

export type Level = "error" | "warning" | "info";

export interface Issue {
  level: Level;
  code: string;
  params: Record<string, unknown>;
}

export type StepStatus = "ok" | "warning" | "error" | "pending";

export interface Report {
  steps: Record<string, StepStatus>;
  issues: Issue[];
}

export interface Variable {
  key: string;
  name: string;
  association: "point" | "cell";
  unit: string | null;
  unit_source: "header" | "user" | null;
  components: number;
  dtype: string;
  count: number;
  min: (number | null)[];
  max: (number | null)[];
  nan_count: number;
  inf_count: number;
  empty_count?: number;
  magnitude?: { min: number | null; max: number | null };
}

export interface CsvColumn {
  name: string;
  header: string;
  unit: string | null;
  numeric: boolean;
  empty_count: number;
  text_count: number;
}

export interface Coordinates {
  system: "cartesian";
  columns: { x: string | null; y: string | null; z: string | null } | null;
  source: "detected" | "user" | "file";
  planar: boolean;
  length_unit?: string | null;
  length_unit_source?: "header" | "user" | "format" | null;
  units_differ?: string[] | null;
}

export interface TimeInfo {
  source: string;
  chosen_by?: "detected" | "user";
  column: string | null;
  distinct: number;
  min: number | null;
  max: number | null;
  values?: number[];
}

/** 입체 중심 하나. atom 은 파일의 원자 번호(0부터). label: R · S · r · s(가짜 비대칭) · ?(정해지지 않음). */
export interface StereoCenter {
  atom: number;
  element: string;
  label: string;
}

export type ChiralityStatus = "chiral" | "achiral" | "meso" | "undetermined";

export interface MoleculeStereo {
  status: ChiralityStatus;
  source: "3d_coordinates" | "wedge_bonds";
  centers: StereoCenter[];
  unassigned: number;
  double_bonds: { atoms: [number, number]; label: string }[];
  smiles: string;
  mirror_smiles: string;
  method: string;
  rule: string;
}

export interface MoleculeMeta {
  format: "mol" | "sdf" | "pdb";
  title: string;
  formula: string;
  atoms: number;
  heavy_atoms: number;
  bonds: number;
  dimension: "2d" | "3d";
  molecules_in_file: number;
  models: number;
  stereo: MoleculeStereo;
}

/** 분자 표시(좌표는 display/positions). bonds 는 원자 번호 두 개씩. */
export interface MoleculeDisplay {
  elements: number[];
  bonds: number[];
  orders: number[];
}

export interface DatasetMeta {
  kind: "table" | "mesh" | "molecule";
  molecule?: MoleculeMeta;
  foam?: { times: number[]; shown_time: number | null; patches: string[]; case: string };
  n_points: number;
  n_cells?: number;
  bounds: number[] | null;
  variables: Variable[];
  coordinates: Coordinates;
  time: TimeInfo | null;
  row_count?: number;
  blank_rows?: number;
  encoding?: string;
  delimiter?: string;
  columns?: CsvColumn[];
  vtk_type?: string;
  cell_types?: Record<string, number>;
  image?: { dimensions: number[]; spacing: number[]; origin: number[] };
}

export interface DisplayVariable {
  key: string;
  name: string;
  association: "point" | "cell";
  components: number;
  index: number;
}

export interface DisplayManifest {
  kind: "mesh" | "points" | "molecule" | "bbox" | "none";
  point_count: number;
  triangle_count: number;
  bond_count?: number;
  points_total: number;
  stride: number;
  skipped: number;
  bounds: number[] | null;
  origin: Vec3;
  planar: boolean;
  time_steps: { column: string; values: number[]; counts: number[]; totals: number[] } | null;
  variables: DisplayVariable[];
  method: string | null;
  precision: string;
  reason: string | null;
  source_sha256: string;
  derived_at: string;
}

export type DatasetStatus = "processing" | "ready" | "failed" | "cancelled";

export interface Mapping {
  x: string;
  y: string;
  z: string | null;
  time: string | null;
}

export interface Dataset {
  id: number;
  project_id: number;
  filename: string;
  format: string;
  sha256: string;
  size: number;
  status: DatasetStatus;
  is_sample: boolean;
  meta: DatasetMeta | null;
  report: Report | null;
  display: DisplayManifest | null;
  mapping: Mapping | null;
  created_at: string;
  updated_at: string;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface Job {
  id: number;
  project_id: number | null;
  dataset_id: number | null;
  kind: string;
  status: JobStatus;
  progress: number;
  step: string | null;
  steps: string[];
  cancel_requested: boolean;
  error: { code: string; params: Record<string, unknown> } | null;
  log: string[];
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface DatasetJob {
  dataset: Dataset;
  job: Job;
}

export interface DatasetEvent {
  id: number;
  kind: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface Preview {
  columns: string[];
  rows: string[][];
  truncated: boolean;
}

export interface FormatInfo {
  ext: string;
  label: string;
  category: string;
  implemented: boolean;
}

export interface FeatureInfo {
  implemented: boolean;
  phase: number | null;
}

export interface Capabilities {
  formats: FormatInfo[];
  features: Record<string, FeatureInfo>;
  samples: { name: string; filename: string; formula: string }[];
  analyses: { kind: AnalysisKind; needs: string }[];
  limits: { max_upload_mb: number; max_display_points: number; max_display_triangles: number; max_volume_voxels: number };
  render?: { blender: string | null; ffmpeg: string | null; available: boolean; engine: string; device: string; outputs: string[] };
  simulation?: SimulationEngine & { cases: string[] };
}

export interface VariableStats {
  components: number;
  min: (number | null)[];
  max: (number | null)[];
  magnitude?: { min: number | null; max: number | null };
}

export interface DerivedVariable extends DisplayVariable, VariableStats {}

export interface DerivedManifest {
  kind: "mesh" | "lines" | "points" | "glyphs" | "volume" | "empty";
  point_count: number;
  triangle_count: number;
  segment_count: number;
  glyph_count: number;
  points_total: number;
  stride: number;
  bounds: number[] | null;
  origin: Vec3;
  variables: DerivedVariable[];
  volume: { dimensions: Vec3; spacing: Vec3; origin: Vec3; association: "point" | "cell"; stride: number } | null;
  method: Record<string, unknown>;
  precision: string;
  source_sha256: string;
  derived_at: string;
}

export interface Derivation {
  id: number;
  project_id: number;
  dataset_id: number;
  kind: AnalysisKind;
  params: AnalysisParams;
  status: "processing" | "ready" | "failed" | "cancelled";
  display: DerivedManifest | null;
  error: { code: string; params: Record<string, unknown> } | null;
  issues: Issue[];
  created_at: string;
  updated_at: string;
}

export interface Series {
  id: number;
  project_id: number;
  name: string;
  dataset_ids: number[];
  times: (number | null)[];
  time_source: "field" | "order";
  stats: Record<string, VariableStats>;
  created_at: string;
}

export interface Health {
  status: string;
  version: string;
  database: string;
  storage: string;
  job_runner: string;
  running_jobs: number;
  libraries: Record<string, string>;
}

export const TERMINAL_JOB: JobStatus[] = ["succeeded", "failed", "cancelled"];

export type PresetKind = "display" | "style" | "graph";

export interface DisplayPresetData {
  color_map: ColorMapName;
  point_size: number;
  line_width: number;
  glyph_scale: number;
  opacity: number;
  wireframe: boolean;
  material: Material;
}

export interface Preset {
  id: number;
  kind: PresetKind;
  name: string;
  data: Record<string, unknown>;
  created_at: string;
}

export type AssistantAction =
  | { type: "add_dataset"; dataset_id: number; variable: string | null; component: Component; color_map: ColorMapName | null }
  | { type: "set_display"; object_id: string; variable: string | null; component: Component; color_map: ColorMapName | null }
  | { type: "add_analysis"; dataset_id: number; params: AnalysisParams; variable: string | null; component: Component; color_map: ColorMapName | null }
  | { type: "set_view"; background: string | null; grid: boolean | null; axes: boolean | null }
  | { type: "camera"; preset: "front" | "side" | "top" | "perspective" | "iso" | "fit" }
  | { type: "style"; name: "paper" | "presentation" | "cinematic" }
  | { type: "outliers"; dataset_id: number; variable: string; component: "magnitude" | number };

export interface AssistantPlan {
  planner: "rules";
  text: string;
  actions: AssistantAction[];
  notes: { code: string; params: Record<string, unknown> }[];
}

export interface OutlierReport {
  dataset_id: number;
  variable: string;
  values: string;
  count: number;
  finite: number;
  nan: number;
  inf: number;
  method: string;
  min?: number;
  max?: number;
  q1: number | null;
  median?: number;
  q3: number | null;
  lower: number | null;
  upper: number | null;
  below: number;
  above: number;
  z_count: number;
}

export interface Annotation {
  kind: "text" | "label" | "arrow" | "measure";
  x: number;
  y: number;
  x2: number | null;
  y2: number | null;
  text: string;
  color: string;
}

export interface FigurePanel {
  id: string;
  label: string;
  title: string;
  source: { kind: "empty" | "render" | "image"; render_id: number | null; asset_id: number | null; pixel_size: number | null; unit: string | null };
  colorbar: { show: boolean; object_id: string | null; label: string | null; orientation: "vertical" | "horizontal" };
  scale_bar: { show: boolean; length: number; unit: string; position: "lower right" | "lower left" | "upper right" | "upper left"; color: string };
  annotations: Annotation[];
  x_label: string;
  y_label: string;
}

export interface LegendItem {
  label: string;
  color: string;
  kind: "patch" | "line" | "marker";
}

export interface FigureSpec {
  width_mm: number;
  height_mm: number;
  dpi: number;
  rows: number;
  cols: number;
  font_pt: number;
  background: string;
  text_color: string;
  panels: FigurePanel[];
  legend: LegendItem[];
  legend_position: "bottom" | "right" | "none";
}

export interface FigureInfo {
  id: number;
  project_id: number;
  name: string;
  spec: FigureSpec;
  created_at: string;
  updated_at: string;
}

export interface FigureAsset {
  id: number;
  project_id: number;
  filename: string;
  size: number;
  width: number;
  height: number;
  created_at: string;
}

export interface FigurePreview {
  image: string;
  width: number;
  height: number;
  panels: { id: string; box: [number, number, number, number] }[];
  warnings: { code: string; params: Record<string, unknown> }[];
}

export interface SimulationEngine {
  wsl: boolean;
  distro: string | null;
  openfoam: string | null;
  bashrc: string | null;
  available: boolean;
}

export interface CavityParams {
  lid_velocity: number;
  viscosity: number;
  cells: number;
  end_time: number;
  write_interval: number;
}

export interface SimulationPlan {
  length: number;
  dx: number;
  delta_t: number;
  steps: number;
  write_every: number;
  writes: number;
  reynolds: number;
  courant: number;
  notes: { code: string; params: Record<string, unknown> }[];
}

export interface Simulation {
  id: number;
  project_id: number;
  job_id: number | null;
  kind: string;
  params: CavityParams;
  plan: SimulationPlan;
  engine: SimulationEngine;
  status: "processing" | "ready" | "failed" | "cancelled";
  dataset_id: number | null;
  log: string[];
  error: { code: string; params: Record<string, unknown> } | null;
  created_at: string;
  finished_at: string | null;
}

/** 논문에 묻기(RAG) */
export interface RagIndex {
  sha256: string;
  pages: number;
  chunks: number;
}

export interface RagCitation {
  quote: string;
  page: number;
  verified: boolean;
}

export interface RagAnswer {
  id: string;
  question: string;
  answer: string;
  citations: RagCitation[];
  sources: number[];
  grounded: boolean;
  model: string;
  usage: { input_tokens: number; output_tokens: number };
  cost_job: CostJob;
}
