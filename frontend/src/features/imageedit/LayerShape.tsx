"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { insetBox, type Box } from "./geometry";
import type { Calibration, FontKey, Layer, TextLayer } from "./types";

/** 글꼴(서버 render.py FAMILIES 와 같은 순서, 뒤는 한중일 대체 글꼴). */
export const FONTS: Record<FontKey, string> = {
  sans: "'DejaVu Sans', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif",
  arial: "Arial, 'Liberation Sans', 'DejaVu Sans', 'Malgun Gothic', sans-serif",
  serif: "'Times New Roman', 'DejaVu Serif', 'Batang', serif",
};
export const FONT = FONTS.sans;

/** 글자: 실제 크기를 재서 배경 상자(서버 bbox pad 0.15)와 고르기 상자에 쓴다. */
function TextShape({ layer, onMeasure }: { layer: TextLayer; onMeasure?: (id: string, box: Box) => void }) {
  const ref = useRef<SVGTextElement>(null);
  const [box, setBox] = useState<Box | null>(null);
  const key = `${layer.text}|${layer.size}|${layer.font}|${layer.bold}|${layer.italic}|${layer.x}|${layer.y}`;
  const turn = layer.rotation ? `rotate(${layer.rotation} ${layer.x} ${layer.y})` : undefined;
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const b = el.getBBox();
    const next = { x: b.x, y: b.y, w: b.width, h: b.height };
    setBox(next);
    onMeasure?.(layer.id, next);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const pad = layer.size * 0.15;
  const lines = layer.text.split("\n");
  return (
    <g opacity={layer.opacity} transform={turn}>
      {layer.background && box ? <rect x={box.x - pad} y={box.y - pad} width={box.w + pad * 2} height={box.h + pad * 2} fill={layer.background} /> : null}
      <text ref={ref} x={layer.x} y={layer.y} fill={layer.color} fontSize={layer.size} fontFamily={FONTS[layer.font ?? "sans"]}
        fontWeight={layer.bold ? 700 : 400} fontStyle={layer.italic ? "italic" : "normal"} dominantBaseline="text-before-edge" style={{ whiteSpace: "pre" }}>
        {lines.map((line, i) => (
          <tspan key={i} x={layer.x} dy={i === 0 ? 0 : layer.size * 1.15}>{line || " "}</tspan>
        ))}
      </text>
    </g>
  );
}

function head(x: number, y: number, ux: number, uy: number, size: number, color: string) {
  const bx = x - ux * size, by = y - uy * size, half = size / 2;
  return <polygon points={`${x},${y} ${bx - uy * half},${by + ux * half} ${bx + uy * half},${by - ux * half}`} fill={color} />;
}

interface Props {
  layer: Layer;
  calibration: Calibration | null;
  /** 확대 삽입용: 지금 그림(보정까지 끝난 것)의 주소와 크기. */
  image?: { url: string; width: number; height: number } | null;
  onMeasure?: (id: string, box: Box) => void;
}

/** 레이어 하나를 SVG 로(서버 내보내기 render.py 와 같은 기준: 글자 (x, y) 는 왼쪽 위, 축척 막대 (x, y) 는 왼쪽 아래). */
export function LayerShape({ layer, calibration, image, onMeasure }: Props) {
  if (!layer.visible) return null;
  const o = layer.opacity;
  if (layer.kind === "text") return <TextShape layer={layer} onMeasure={onMeasure} />;
  if (layer.kind === "line" || layer.kind === "arrow") {
    const dash = layer.dash ? `${layer.width * 4} ${layer.width * 3}` : undefined;
    if (layer.kind === "line") return <line x1={layer.x1} y1={layer.y1} x2={layer.x2} y2={layer.y2} stroke={layer.color} strokeWidth={layer.width} strokeDasharray={dash} opacity={o} />;
    const dx = layer.x2 - layer.x1, dy = layer.y2 - layer.y1;
    const len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len;
    const size = Math.min(layer.head, layer.both ? len / 2 : len);
    const sx = layer.both ? layer.x1 + ux * size : layer.x1, sy = layer.both ? layer.y1 + uy * size : layer.y1;
    return (
      <g opacity={o}>
        <line x1={sx} y1={sy} x2={layer.x2 - ux * size} y2={layer.y2 - uy * size} stroke={layer.color} strokeWidth={layer.width} strokeDasharray={dash} />
        {size > 0 ? head(layer.x2, layer.y2, ux, uy, size, layer.color) : null}
        {size > 0 && layer.both ? head(layer.x1, layer.y1, -ux, -uy, size, layer.color) : null}
      </g>
    );
  }
  if (layer.kind === "path") {
    return <path d={layer.d} fill={layer.fill ?? "none"} stroke={layer.width > 0 ? layer.color : "none"} strokeWidth={layer.width}
      strokeDasharray={layer.dash ? `${layer.width * 4} ${layer.width * 3}` : undefined} strokeLinejoin="round" opacity={o} />;
  }
  if (layer.kind === "rect" || layer.kind === "ellipse") {
    const common = { fill: layer.fill ?? "none", stroke: layer.width > 0 ? layer.color : "none", strokeWidth: layer.width, opacity: o };
    return layer.kind === "rect"
      ? <rect x={layer.x} y={layer.y} width={layer.w} height={layer.h} {...common} />
      : <ellipse cx={layer.x + layer.w / 2} cy={layer.y + layer.h / 2} rx={layer.w / 2} ry={layer.h / 2} {...common} />;
  }
  if (layer.kind === "inset") {
    if (!image) return null;
    // 원래 네모는 편집 목록과 같은 반올림(서버 inset_source)
    const x0 = Math.max(0, Math.floor(layer.sx + 0.5)), y0 = Math.max(0, Math.floor(layer.sy + 0.5));
    const x1 = Math.min(image.width, Math.floor(layer.sx + layer.sw + 0.5)), y1 = Math.min(image.height, Math.floor(layer.sy + layer.sh + 0.5));
    if (x1 <= x0 || y1 <= y0) return null;
    const box = insetBox(layer);
    const h = (box.w * (y1 - y0)) / (x1 - x0);
    return (
      <g opacity={o}>
        <svg x={box.x} y={box.y} width={box.w} height={h} viewBox={`${x0} ${y0} ${x1 - x0} ${y1 - y0}`} preserveAspectRatio="none" overflow="hidden">
          <image href={image.url} x={0} y={0} width={image.width} height={image.height} style={{ imageRendering: "pixelated" }} />
        </svg>
        {layer.width > 0 ? <rect x={box.x} y={box.y} width={box.w} height={h} fill="none" stroke={layer.color} strokeWidth={layer.width} /> : null}
        {layer.width > 0 && layer.show_source ? <rect x={x0} y={y0} width={x1 - x0} height={y1 - y0} fill="none" stroke={layer.color} strokeWidth={layer.width} /> : null}
      </g>
    );
  }
  // 축척 막대: 보정이 없으면 그리지 않는다(서버도 내보내지 않음)
  if (!calibration) return null;
  const len = layer.length / calibration.pixel_size;
  return (
    <g opacity={o}>
      <rect x={layer.x} y={layer.y - layer.thickness} width={len} height={layer.thickness} fill={layer.color} />
      {layer.show_label ? (
        <text x={layer.x + len / 2} y={layer.y - layer.thickness - layer.label_size * 0.25} fill={layer.color} fontSize={layer.label_size} fontFamily={FONT}
          textAnchor="middle" dominantBaseline="text-after-edge">
          {`${layer.length} ${calibration.unit}`}
        </text>
      ) : null}
    </g>
  );
}
