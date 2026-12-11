"use client";

import type { Calibration, Layer } from "./types";

export const FONT = "'DejaVu Sans', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif";

/** 레이어 하나를 SVG 로(서버 내보내기 render.py 와 같은 기준: 글자 (x, y) 는 왼쪽 위, 축척 막대 (x, y) 는 왼쪽 아래). */
export function LayerShape({ layer, calibration }: { layer: Layer; calibration: Calibration | null }) {
  if (!layer.visible) return null;
  const o = layer.opacity;
  if (layer.kind === "text") {
    const lines = layer.text.split("\n");
    return (
      <text x={layer.x} y={layer.y} fill={layer.color} opacity={o} fontSize={layer.size} fontFamily={FONT} fontWeight={layer.bold ? 700 : 400}
        dominantBaseline="text-before-edge" style={{ whiteSpace: "pre" }}>
        {lines.map((line, i) => (
          <tspan key={i} x={layer.x} dy={i === 0 ? 0 : layer.size * 1.15}>{line || " "}</tspan>
        ))}
      </text>
    );
  }
  if (layer.kind === "line") {
    return <line x1={layer.x1} y1={layer.y1} x2={layer.x2} y2={layer.y2} stroke={layer.color} strokeWidth={layer.width} opacity={o} />;
  }
  if (layer.kind === "arrow") {
    const dx = layer.x2 - layer.x1, dy = layer.y2 - layer.y1;
    const len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len;
    const head = Math.min(layer.head, len);
    const bx = layer.x2 - ux * head, by = layer.y2 - uy * head;
    const half = head / 2;
    return (
      <g opacity={o}>
        <line x1={layer.x1} y1={layer.y1} x2={bx} y2={by} stroke={layer.color} strokeWidth={layer.width} />
        {head > 0 ? <polygon points={`${layer.x2},${layer.y2} ${bx - uy * half},${by + ux * half} ${bx + uy * half},${by - ux * half}`} fill={layer.color} /> : null}
      </g>
    );
  }
  if (layer.kind === "rect" || layer.kind === "ellipse") {
    const common = { fill: layer.fill ?? "none", stroke: layer.width > 0 ? layer.color : "none", strokeWidth: layer.width, opacity: o };
    return layer.kind === "rect"
      ? <rect x={layer.x} y={layer.y} width={layer.w} height={layer.h} {...common} />
      : <ellipse cx={layer.x + layer.w / 2} cy={layer.y + layer.h / 2} rx={layer.w / 2} ry={layer.h / 2} {...common} />;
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
