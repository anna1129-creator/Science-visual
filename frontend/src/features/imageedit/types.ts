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
}
export type FontKey = "sans" | "arial" | "serif";
export type TextLayer = LayerBase & {
  kind: "text"; x: number; y: number; text: string; size: number; color: string; bold: boolean; italic: boolean; font: FontKey; background: string | null;
};
type LineProps = LayerBase & { x1: number; y1: number; x2: number; y2: number; color: string; width: number; head: number; dash: boolean; both: boolean };
type BoxProps = LayerBase & { x: number; y: number; w: number; h: number; color: string; width: number; fill: string | null };
export type LineLayer = LineProps & { kind: "line" };
export type ArrowLayer = LineProps & { kind: "arrow" };
export type RectLayer = BoxProps & { kind: "rect" };
export type EllipseLayer = BoxProps & { kind: "ellipse" };
export type ScaleBarLayer = LayerBase & {
  kind: "scale_bar"; x: number; y: number; length: number; thickness: number; color: string; label_size: number; show_label: boolean;
};
/** 확대 삽입: 그림의 네모(sx, sy, sw, sh)를 (x, y) 에 폭 w 로 크게. */
export type InsetLayer = LayerBase & {
  kind: "inset"; sx: number; sy: number; sw: number; sh: number; x: number; y: number; w: number; color: string; width: number; show_source: boolean;
};
export type Layer = TextLayer | LineLayer | ArrowLayer | RectLayer | EllipseLayer | ScaleBarLayer | InsetLayer;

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

export const NEUTRAL: Adjust = { black: 0, white: 255, brightness: 0, contrast: 0, gamma: 1, saturation: 0, grayscale: false, invert: false, tint: "none" };

export function emptySpec(): ImageEditSpec {
  return { content: "research_image", ops: [], adjust: { ...NEUTRAL }, layers: [], calibration: null, dpi: 300 };
}
