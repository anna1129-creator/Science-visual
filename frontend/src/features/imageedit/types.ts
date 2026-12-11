/** 그림 파일 편집 사양(서버 app/imageedit/schemas.py 와 같은 모양). 좌표는 픽셀, 왼쪽 위가 0. */

export type CropOp = { kind: "crop"; x: number; y: number; w: number; h: number };
export type RotateOp = { kind: "rotate"; turns: 1 | 2 | 3 };
export type FlipOp = { kind: "flip"; axis: "h" | "v" };
export type RegionAdjustOp = { kind: "region_adjust"; x: number; y: number; w: number; h: number; brightness: number; contrast: number };
export type EraseOp = { kind: "erase"; x: number; y: number; w: number; h: number; color: string };
export type CloneOp = { kind: "clone"; x: number; y: number; w: number; h: number; dx: number; dy: number };
export type EditOp = CropOp | RotateOp | FlipOp | RegionAdjustOp | EraseOp | CloneOp;

export const PARTIAL_OPS: EditOp["kind"][] = ["region_adjust", "erase", "clone"];
export const isPartial = (op: EditOp) => PARTIAL_OPS.includes(op.kind);

export interface Adjust {
  brightness: number;
  contrast: number;
  gamma: number;
  grayscale: boolean;
}

interface LayerBase {
  id: string;
  name: string;
  visible: boolean;
  opacity: number;
}
export type TextLayer = LayerBase & { kind: "text"; x: number; y: number; text: string; size: number; color: string; bold: boolean };
type LineProps = LayerBase & { x1: number; y1: number; x2: number; y2: number; color: string; width: number; head: number };
type BoxProps = LayerBase & { x: number; y: number; w: number; h: number; color: string; width: number; fill: string | null };
export type LineLayer = LineProps & { kind: "line" };
export type ArrowLayer = LineProps & { kind: "arrow" };
export type RectLayer = BoxProps & { kind: "rect" };
export type EllipseLayer = BoxProps & { kind: "ellipse" };
export type ScaleBarLayer = LayerBase & {
  kind: "scale_bar"; x: number; y: number; length: number; thickness: number; color: string; label_size: number; show_label: boolean;
};
export type Layer = TextLayer | LineLayer | ArrowLayer | RectLayer | EllipseLayer | ScaleBarLayer;

export interface Calibration {
  pixel_size: number;
  unit: string;
}

/** 그림 종류(서버 schemas.py CONTENT_KINDS). 학술지 규정이 종류마다 달라 잠금이 달라진다. */
export const CONTENT_KINDS = ["research_image", "chart", "illustration"] as const;
export type ContentKind = (typeof CONTENT_KINDS)[number];
/** 제출처가 있을 때 부분 보정을 잠그는 종류(직접 그린 모식도는 손 편집 자유). */
export const LOCKED_CONTENT: readonly ContentKind[] = ["research_image", "chart"];

export interface ImageEditSpec {
  content: ContentKind;
  ops: EditOp[];
  adjust: Adjust;
  layers: Layer[];
  calibration: Calibration | null;
  dpi: number;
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

export const NEUTRAL: Adjust = { brightness: 0, contrast: 0, gamma: 1, grayscale: false };

export function emptySpec(): ImageEditSpec {
  return { content: "research_image", ops: [], adjust: { ...NEUTRAL }, layers: [], calibration: null, dpi: 300 };
}
