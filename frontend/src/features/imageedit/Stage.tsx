"use client";

import { useEffect, useRef, useState, type PointerEvent } from "react";
import { hitLayer, layerBox, shiftLayer } from "./geometry";
import { LayerShape } from "./LayerShape";
import type { Pixels } from "./pixels";
import type { Calibration, Layer } from "./types";

export type Tool =
  | "select" | "text" | "label" | "arrow" | "line" | "rect" | "ellipse" | "scale_bar"
  | "crop" | "measure" | "region_adjust" | "erase" | "clone";

/** 끌어서 그리는 도구(시작점 → 끝점). 나머지는 한 번 누르기. */
export const DRAG_TOOLS: Tool[] = ["arrow", "line", "rect", "ellipse", "crop", "measure", "region_adjust", "erase", "clone"];

export type Pt = { x: number; y: number };

type Drag =
  | { mode: "move"; layer: Layer; start: Pt }
  | { mode: "handle"; layer: Layer; which: "start" | "end" | "corner" }
  | { mode: "draw"; start: Pt; end: Pt };

interface Props {
  image: Pixels;
  zoom: number;
  layers: Layer[];
  calibration: Calibration | null;
  selectedId: string | null;
  tool: Tool;
  /** 복제 도구: 고른 원본 네모(붙일 자리를 누르기 전). */
  cloneSource: { x: number; y: number; w: number; h: number } | null;
  onSelect: (id: string | null) => void;
  /** 끄는 동안(final=false)은 기록 없이, 놓을 때(final=true) 실행 취소 기록 하나. */
  onLayer: (layer: Layer, final: boolean) => void;
  onDrawn: (tool: Tool, start: Pt, end: Pt) => void;
  onClick: (tool: Tool, at: Pt) => void;
}

const box = (a: Pt, b: Pt) => ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y) });

/** 가운데 캔버스: 편집한 픽셀(canvas) + 레이어(SVG) + 고르기 · 끌기 · 그리기. */
export function Stage({ image, zoom, layers, calibration, selectedId, tool, cloneSource, onSelect, onLayer, onDrawn, onClick }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const { width: W, height: H } = image;

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    c.width = W;
    c.height = H;
    c.getContext("2d")!.putImageData(new ImageData(new Uint8ClampedArray(image.data), W, H), 0, 0);
  }, [image, W, H]);

  /** 화면 좌표 → 그림 픽셀 좌표. */
  const toImage = (e: PointerEvent): Pt => {
    const r = svg.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * W, y: ((e.clientY - r.top) / r.height) * H };
  };
  const tolerance = 6 / zoom;
  const selected = layers.find((l) => l.id === selectedId) ?? null;

  const down = (e: PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const p = toImage(e);
    (e.target as Element).setPointerCapture?.(e.pointerId);
    const handle = (e.target as SVGElement).dataset?.handle as "start" | "end" | "corner" | undefined;
    if (tool === "select") {
      if (handle && selected) return setDrag({ mode: "handle", layer: selected, which: handle });
      const hit = hitLayer(layers, p, calibration, tolerance);
      onSelect(hit?.id ?? null);
      if (hit) setDrag({ mode: "move", layer: hit, start: p });
      return;
    }
    if (DRAG_TOOLS.includes(tool) && !(tool === "clone" && cloneSource)) return setDrag({ mode: "draw", start: p, end: p });
    onClick(tool, p);
  };

  const move = (e: PointerEvent<SVGSVGElement>) => {
    if (!drag) return;
    const p = toImage(e);
    if (drag.mode === "draw") return setDrag({ ...drag, end: p });
    if (drag.mode === "move") return onLayer(shiftLayer(drag.layer, p.x - drag.start.x, p.y - drag.start.y), false);
    const l = drag.layer;
    if ((l.kind === "line" || l.kind === "arrow") && drag.which !== "corner") {
      onLayer(drag.which === "start" ? { ...l, x1: p.x, y1: p.y } : { ...l, x2: p.x, y2: p.y }, false);
    } else if (l.kind === "rect" || l.kind === "ellipse") {
      onLayer({ ...l, w: Math.max(1, p.x - l.x), h: Math.max(1, p.y - l.y) }, false);
    }
  };

  const up = (e: PointerEvent<SVGSVGElement>) => {
    if (!drag) return;
    const p = toImage(e);
    setDrag(null);
    if (drag.mode === "draw") {
      const moved = Math.hypot(p.x - drag.start.x, p.y - drag.start.y) * zoom;
      if (moved >= 4) onDrawn(tool, drag.start, p);
      return;
    }
    const current = layers.find((l) => l.id === drag.layer.id);
    if (current) onLayer(current, true);
  };

  const sel = selected ? layerBox(selected, calibration) : null;
  const hs = 5 / zoom; // 손잡이 크기(화면 5px)
  const drawing = drag?.mode === "draw" ? drag : null;

  return (
    <div className="relative" style={{ width: W * zoom, height: H * zoom }}>
      <canvas ref={canvas} className="absolute inset-0 h-full w-full" style={{ imageRendering: zoom >= 2 ? "pixelated" : "auto" }} />
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 h-full w-full touch-none select-none"
        style={{ cursor: tool === "select" ? "default" : "crosshair" }} onPointerDown={down} onPointerMove={move} onPointerUp={up}>
        {layers.map((l) => <LayerShape key={l.id} layer={l} calibration={calibration} />)}
        {sel ? <rect x={sel.x} y={sel.y} width={sel.w} height={sel.h} fill="none" stroke="#4fb3ff" strokeWidth={1 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" /> : null}
        {selected && tool === "select" && (selected.kind === "line" || selected.kind === "arrow") ? (
          <>
            <rect data-handle="start" x={selected.x1 - hs} y={selected.y1 - hs} width={hs * 2} height={hs * 2} fill="#ffffff" stroke="#4fb3ff" strokeWidth={1 / zoom} style={{ cursor: "move" }} />
            <rect data-handle="end" x={selected.x2 - hs} y={selected.y2 - hs} width={hs * 2} height={hs * 2} fill="#ffffff" stroke="#4fb3ff" strokeWidth={1 / zoom} style={{ cursor: "move" }} />
          </>
        ) : null}
        {selected && tool === "select" && (selected.kind === "rect" || selected.kind === "ellipse") ? (
          <rect data-handle="corner" x={selected.x + selected.w - hs} y={selected.y + selected.h - hs} width={hs * 2} height={hs * 2} fill="#ffffff" stroke="#4fb3ff" strokeWidth={1 / zoom} style={{ cursor: "nwse-resize" }} />
        ) : null}
        {cloneSource ? <rect {...{ x: cloneSource.x, y: cloneSource.y, width: cloneSource.w, height: cloneSource.h }} fill="none" stroke="#f2a65a" strokeWidth={2 / zoom} strokeDasharray={`${6 / zoom} ${4 / zoom}`} pointerEvents="none" /> : null}
        {drawing ? (
          ["line", "arrow", "measure"].includes(tool) ? (
            <line x1={drawing.start.x} y1={drawing.start.y} x2={drawing.end.x} y2={drawing.end.y} stroke="#4fb3ff" strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          ) : (
            <rect {...(({ x, y, w, h }) => ({ x, y, width: w, height: h }))(box(drawing.start, drawing.end))} fill={tool === "crop" ? "rgba(79,179,255,0.08)" : "none"}
              stroke={tool === "crop" ? "#4fb3ff" : "#f2a65a"} strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          )
        ) : null}
      </svg>
    </div>
  );
}

export { box as dragBox };
