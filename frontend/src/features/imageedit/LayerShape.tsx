"use client";

import { createContext, memo, useContext, useId, useMemo } from "react";
import { layerImages } from "@/lib/api/endpoints";
import { insetBox } from "./geometry";
import { adjustFilter, toneLayer } from "./pixels";
import { FONTS, LINE_HEIGHT, textSize } from "./textSize";
import type { Adjust, Calibration, ImageLayer, Layer, TextLayer } from "./types";

/** 그림 조각의 주소를 만들 때 쓸 프로젝트 번호(편집기가 넣어 준다). */
export const LayerProject = createContext<number | null>(null);

function ImageShape({ layer }: { layer: ImageLayer }) {
  const project = useContext(LayerProject);
  const id = useId();
  if (project === null) return null;
  const cx = layer.x + layer.w / 2, cy = layer.y + layer.h / 2;
  const flip = layer.flip_h || layer.flip_v ? ` translate(${cx} ${cy}) scale(${layer.flip_h ? -1 : 1} ${layer.flip_v ? -1 : 1}) translate(${-cx} ${-cy})` : "";
  return <><AdjustFilter id={id} adjust={layer.adjust} /><image filter={layer.adjust ? `url(#${id})` : undefined} href={layerImages.url(project, layer.src)} x={layer.x} y={layer.y} width={layer.w} height={layer.h} preserveAspectRatio="none" opacity={layer.opacity}
    transform={layer.rotation || flip ? `rotate(${layer.rotation} ${cx} ${cy})${flip}` : undefined} /></>;
}

/** 사진 조각에만 적용하는 보정(서버 apply_adjust 와 같은 계산). */
function AdjustFilter({ id, adjust }: { id: string; adjust?: Adjust | null }) {
  const f = useMemo(() => (adjust ? adjustFilter(adjust) : null), [adjust]);
  if (!f) return null;
  const table = f.table.map((v) => v.toFixed(5)).join(" ");
  return (
    <filter id={id} x="0" y="0" width="1" height="1" colorInterpolationFilters="sRGB">
      <feComponentTransfer>
        <feFuncR type="table" tableValues={table} /><feFuncG type="table" tableValues={table} /><feFuncB type="table" tableValues={table} />
      </feComponentTransfer>
      {f.matrices.map((m, i) => <feColorMatrix key={i} type="matrix" values={m.join(" ")} />)}
    </filter>
  );
}

/** 글자: 배경 상자는 서버 bbox pad 0.15 와 같게. */
function TextShape({ layer }: { layer: TextLayer }) {
  const turn = layer.rotation ? `rotate(${layer.rotation} ${layer.x} ${layer.y})` : undefined;
  const pad = layer.size * 0.15;
  const size = layer.background ? textSize(layer) : null;
  const lines = layer.text.split("\n");
  return (
    <g opacity={layer.opacity} transform={turn}>
      {layer.background && size ? <rect x={layer.x - pad} y={layer.y - pad} width={size.w + pad * 2} height={size.h + pad * 2} fill={layer.background} /> : null}
      <text x={layer.x} y={layer.y} fill={layer.color} fontSize={layer.size} fontFamily={FONTS[layer.font ?? "sans"]}
        fontWeight={layer.bold ? 700 : 400} fontStyle={layer.italic ? "italic" : "normal"} dominantBaseline="text-before-edge" style={{ whiteSpace: "pre" }}>
        {lines.map((line, i) => (
          <tspan key={i} x={layer.x} dy={i === 0 ? 0 : layer.size * LINE_HEIGHT}>{line || " "}</tspan>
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
}

/** 레이어 하나를 SVG 로(서버 내보내기 render.py 와 같은 기준: 글자 (x, y) 는 왼쪽 위, 축척 막대 (x, y) 는 왼쪽 아래). */
export const LayerShape = memo(function LayerShape({ layer: given, calibration, image }: Props) {
  const id = useId();
  if (!given.visible) return null;
  const layer = toneLayer(given);
  const o = layer.opacity;
  if (layer.kind === "text") return <TextShape layer={layer} />;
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
  if (layer.kind === "image") return <ImageShape layer={layer} />;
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
          <AdjustFilter id={id} adjust={layer.adjust} />
          <image filter={layer.adjust ? `url(#${id})` : undefined} href={image.url} x={0} y={0} width={image.width} height={image.height} style={{ imageRendering: "pixelated" }} />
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
        <text x={layer.x + len / 2} y={layer.y - layer.thickness - layer.label_size * 0.25} fill={layer.color} fontSize={layer.label_size} fontFamily={FONTS.sans}
          textAnchor="middle" dominantBaseline="text-after-edge">
          {`${layer.length} ${calibration.unit}`}
        </text>
      ) : null}
    </g>
  );
});
