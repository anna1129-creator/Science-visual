/**
 * 글자 레이어의 실제 크기를 그리기 전에 바로 계산한다(고르기 상자 · 정렬 · 연결 · 배경 상자).
 * 화면에 그린 뒤에 재면 옮기거나 고친 직후에는 예전 상자가 남아서 연결이 어긋난다.
 */
import type { FontKey, TextLayer } from "./types";

/** 글꼴(서버 render.py FAMILIES 와 같은 순서, 뒤는 한중일 대체 글꼴). */
export const FONTS: Record<FontKey, string> = {
  sans: "'DejaVu Sans', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif",
  arial: "Arial, 'Liberation Sans', 'DejaVu Sans', 'Malgun Gothic', sans-serif",
  serif: "'Times New Roman', 'DejaVu Serif', 'Batang', serif",
};

export const LINE_HEIGHT = 1.15;
/** 이 크기로 한 번 재고 비율로 줄인다(작은 글자는 픽셀에 맞춰져 폭이 튄다). */
const PROBE = 100;
const MAX_CACHE = 5000;
const cache = new Map<string, { w: number; h: number }>();
let context: OffscreenCanvasRenderingContext2D | null | undefined;

/** 내보내기(matplotlib)가 쓰는 DejaVu Sans. 컴퓨터에 없으면 화면 글자 폭이 내보낸 그림과 달라지므로 같은 파일을 직접 불러온다. */
const FACES = [["DejaVuSans", "400", "normal"], ["DejaVuSans-Bold", "700", "normal"], ["DejaVuSans-Oblique", "400", "italic"], ["DejaVuSans-BoldOblique", "700", "italic"]];
let fonts: Promise<void> | null = null;

/** 편집기를 그리기 전에 한 번. 못 불러와도 대체 글꼴로 계속한다. */
export function loadFonts(): Promise<void> {
  fonts ??= Promise.all(FACES.map(async ([file, weight, style]) => {
    const face = new FontFace("DejaVu Sans", `url(/fonts/${file}.ttf)`, { weight, style });
    document.fonts.add(await face.load());
  })).then(() => undefined, () => undefined).then(() => cache.clear());
  return fonts;
}

function probe(line: string, font: FontKey, bold: boolean, italic: boolean): { w: number; h: number } {
  if (context === undefined) context = typeof OffscreenCanvas === "undefined" ? null : new OffscreenCanvas(1, 1).getContext("2d");
  if (!context) return { w: Math.max(line.length, 1) * 0.6, h: LINE_HEIGHT }; // 브라우저가 아니면(테스트) 어림
  const key = `${font}|${bold}|${italic}|${line}`;
  const known = cache.get(key);
  if (known) return known;
  context.font = `${italic ? "italic " : ""}${bold ? 700 : 400} ${PROBE}px ${FONTS[font]}`;
  const m = context.measureText(line || " ");
  const size = { w: m.width / PROBE, h: (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent) / PROBE };
  if (cache.size >= MAX_CACHE) cache.clear();
  cache.set(key, size);
  return size;
}

/** 큰 글자(A · l · d) 높이 ÷ 글자 크기(Arial). */
const CAP = 0.72;

/** 사진 속 글자 줄(box) 자리에 다시 친 글자. 같은 내용이면 폭까지 맞추고, 다른 내용이면 크기만 맞춰 가운데에 둔다. */
export function fitText(box: { x: number; y: number; w: number; h: number }, tall: number, text: string, bold: boolean): { x: number; y: number; size: number } {
  const one = textSize({ text, size: 1, font: "arial", bold, italic: false });
  const byHeight = tall / CAP, byWidth = box.w / one.w;
  const size = Math.max(4, Math.abs(byWidth / byHeight - 1) < 0.2 ? byWidth : byHeight);
  return { x: box.x + (box.w - one.w * size) / 2, y: box.y + (box.h - one.h * size) / 2, size };
}

/** 돌리기 전 글자 크기(왼쪽 위가 layer.x, layer.y). */
export function textSize(layer: Pick<TextLayer, "text" | "size" | "font" | "bold" | "italic">): { w: number; h: number } {
  const lines = layer.text.split("\n").map((line) => probe(line, layer.font ?? "sans", layer.bold, layer.italic));
  const last = lines[lines.length - 1];
  return { w: Math.max(...lines.map((l) => l.w)) * layer.size, h: ((lines.length - 1) * LINE_HEIGHT + last.h) * layer.size };
}
