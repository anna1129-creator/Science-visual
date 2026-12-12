/** 그림 파일 편집 사양(서버 app/imageedit/schemas.py 와 같은 모양). 좌표는 픽셀, 왼쪽 위가 0. */

export type CropOp = { kind: "crop"; x: number; y: number; w: number; h: number };
export type RotateOp = { kind: "rotate"; turns: 1 | 2 | 3 };
export type FlipOp = { kind: "flip"; axis: "h" | "v" };
export type PadOp = { kind: "pad"; top: number; right: number; bottom: number; left: number; color: string };
export type RegionAdjustOp = { kind: "region_adjust"; x: number; y: number; w: number; h: number; brightness: number; contrast: number };
export type EraseOp = { kind: "erase"; x: number; y: number; w: number; h: number; color: string };
export type CloneOp = { kind: "clone"; x: number; y: number; w: number; h: number; dx: number; dy: number };
export type EditOp = CropOp | RotateOp | FlipOp | PadOp | RegionAdjustOp | EraseOp | CloneOp;

export const PARTIAL_OPS: EditOp["kind"][] = ["region_adjust", "erase", "clone"];
export const isPartial = (op: EditOp) => PARTIAL_OPS.includes(op.kind);

export const TINTS = { green: "#00ff00", magenta: "#ff00ff", red: "#ff0000", blue: "#0000ff", cyan: "#00ffff", yellow: "#ffff00" } as const;
export type Tint = "none" | keyof typeof TINTS;

export interface Adjust {
  black: number;
  white: number;
  brightness: number;
  contrast: number;
  gamma: number;
  saturation: number;
  grayscale: boolean;
  invert: boolean;
  tint: Tint;
}

interface LayerBase {
  id: string;
  name: string;
  visible: boolean;
  locked: boolean;
  opacity: number;
  /** 묶음 이름: 같은 묶음은 같이 골라지고 같이 움직인다. */
  group?: string | null;
  /** 어느 장면의 요소인지(없으면 그림 전체의 것). */
  scene?: string | null;
  /** 이 요소에만 적용하는 보정(사진은 픽셀에, 선 · 도형 · 글자는 색에). */
  adjust?: Adjust | null;
}
export type FontKey = "sans" | "arial" | "serif";
export type TextLayer = LayerBase & {
  kind: "text"; x: number; y: number; text: string; size: number; color: string; bold: boolean; italic: boolean; font: FontKey; background: string | null;
  /** (x, y) 를 중심으로 시계 방향 각도. 예전 문서에는 없다. */
  rotation?: number;
};
type LineProps = LayerBase & { x1: number; y1: number; x2: number; y2: number; color: string; width: number; head: number; dash: boolean; both: boolean };
type BoxProps = LayerBase & { x: number; y: number; w: number; h: number; color: string; width: number; fill: string | null };
export type LineLayer = LineProps & { kind: "line" };
export type ArrowLayer = LineProps & { kind: "arrow" };
export type RectLayer = BoxProps & { kind: "rect" };
export type EllipseLayer = BoxProps & { kind: "ellipse" };
/** 자유 모양: d 는 절대 좌표 M · L · C · Z(논문 그림에서 꺼낸 선 · 도형, 펜 · 도형 도구). */
export type PathLayer = LayerBase & { kind: "path"; d: string; color: string; width: number; fill: string | null; dash: boolean };
export type ScaleBarLayer = LayerBase & {
  kind: "scale_bar"; x: number; y: number; length: number; thickness: number; color: string; label_size: number; show_label: boolean;
};
/** 확대 삽입: 그림의 네모(sx, sy, sw, sh)를 (x, y) 에 폭 w 로 크게. */
export type InsetLayer = LayerBase & {
  kind: "inset"; sx: number; sy: number; sw: number; sh: number; x: number; y: number; w: number; color: string; width: number; show_source: boolean;
};
/** 그림 조각: 논문 그림 속 사진 · 그러데이션 · 점이 너무 많은 부분. 픽셀은 서버에 보관한 PNG(src = 해시). */
export type ImageRole = "photo" | "shade" | "points" | "shape";
export type ImageLayer = LayerBase & {
  kind: "image"; src: string; role: ImageRole; x: number; y: number; w: number; h: number;
  /** 가운데를 중심으로 시계 방향 각도. 뒤집기를 먼저 하고 돌린다. */
  rotation: number; flip_h: boolean; flip_v: boolean;
  /** 사진에서 떼어 낸 글자 줄이면 다시 칠 때 쓸 크기 · 굵기 · 색. */
  look?: { size: number; bold: boolean; color: string; caption: boolean } | null;
};
/** 한 장으로 붙은 모식도를 뗀 결과(자리와 길이는 사진에 대한 비율, scene 은 0부터). */
export interface TakenApart {
  pieces: { src: string; kind: "object" | "text"; scene: number | null; x: number; y: number; w: number; h: number; tall: number; bold: boolean; color: string; caption: boolean }[];
  arrows: { x1: number; y1: number; x2: number; y2: number; width: number; head: number; both: boolean; color: string; scene: number | null; start: number | null }[];
  scenes: number;
}
export type Layer = TextLayer | LineLayer | ArrowLayer | RectLayer | EllipseLayer | PathLayer | ScaleBarLayer | InsetLayer | ImageLayer;

/** 요소 사이 연결(links.ts 설명 참고). */
export type LinkEnd = "start" | "end" | "all";
export type Link = { id: string; from: string; to: string; end: LinkEnd; fx: number; fy: number; mode: "follow" | "stay" };

export interface Calibration {
  pixel_size: number;
  unit: string;
}

/** 그림 종류(서버 schemas.py CONTENT_KINDS). 학술지 규정이 종류마다 달라 잠금이 달라진다. */
export const CONTENT_KINDS = ["research_image", "chart", "illustration"] as const;
export type ContentKind = (typeof CONTENT_KINDS)[number];
/** 제출처가 있을 때 부분 보정을 잠그는 종류(직접 그린 모식도는 손 편집 자유). */
export const LOCKED_CONTENT: readonly ContentKind[] = ["research_image", "chart"];

/** 논문 그림에서 가져온 문서의 출처와, 모양으로 옮기지 못한 것의 수. */
export interface Origin {
  sha256: string;
  page: number;
  region: number[] | null;
  points: number;
  traced: number;
  skipped: number;
  truncated: number;
  checked: boolean;
}

/** 장면 속 그림 하나를 다시 그릴 때 쓰는 값(서버 SceneArt). 그림의 요소들은 group 으로 찾는다. */
export interface SceneArt {
  group: string; name: string; x: number; y: number; r: number; half: number | null;
  /** 그렸을 때 차지한 상자 [x, y, 폭, 높이]. 지금 상자와 견주면 옮기거나 키웠는지 알 수 있다. */
  box?: [number, number, number, number] | null; alone: boolean;
  shape: string | null; metal: string | null; shell: boolean; porous: boolean; cavity: boolean; seed: boolean; vessel: string;
  parts: string[]; hand: "left" | "right"; values: Record<string, number>; yaw: number | null; pitch: number | null;
}
export interface Scene {
  id: string; name: string; kind: "step" | "structure" | "comparison" | "area"; x: number; y: number; w: number; h: number;
  /** 한 줄로 이어진 단계(순서를 바꿀 수 있음). */
  chain: boolean;
  arts: SceneArt[];
}
/** 장면 그림을 고칠 때 고를 수 있는 것(서버 scene-choices). */
export interface SceneChoices {
  built_from_parts: boolean; has_metal: boolean; has_hand: boolean; shapes: string[]; metals: string[]; vessels: string[];
  parts: { id: string; label: string }[]; values: { name: string; label: string; unit: string; value: number }[];
}

export interface ImageEditSpec {
  content: ContentKind;
  ops: EditOp[];
  adjust: Adjust;
  layers: Layer[];
  links: Link[];
  calibration: Calibration | null;
  dpi: number;
  origin?: Origin | null;
  /** 읽은 논문에서 그린 그림이면 어느 논문의 어느 읽기인지. */
  paper?: { sha256: string; read_id: string } | null;
  scenes: Scene[];
  /** 장면마다 따로 만든 그림이면 어느 그림의 몇째 장면인지. */
  set?: { of: number; index: number; name: string } | null;
}

export interface ImageDoc {
  id: number;
  project_id: number;
  asset_id: number;
  name: string;
  spec: ImageEditSpec;
  created_at: string;
  updated_at: string;
}

export const NEUTRAL: Adjust = { black: 0, white: 255, brightness: 0, contrast: 0, gamma: 1, saturation: 0, grayscale: false, invert: false, tint: "none" };

export function emptySpec(): ImageEditSpec {
  return { content: "research_image", ops: [], adjust: { ...NEUTRAL }, layers: [], links: [], scenes: [], calibration: null, dpi: 300 };
}
