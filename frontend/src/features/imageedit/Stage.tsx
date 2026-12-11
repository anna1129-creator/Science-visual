"use client";

import { useEffect, useRef, useState, type PointerEvent } from "react";
import { hitLayer, insetBox, layerBox, shiftLayer, type Box } from "./geometry";
import { LayerShape } from "./LayerShape";
import type { Pixels } from "./pixels";
import type { Calibration, Layer } from "./types";

export type Tool =
  | "select" | "hand" | "text" | "label" | "arrow" | "line" | "rect" | "ellipse" | "scale_bar" | "inset"
  | "crop" | "measure" | "eyedropper" | "region_adjust" | "erase" | "clone";

/** 끌어서 그리는 도구(시작점 → 끝점). 나머지는 한 번 누르기. */
export const DRAG_TOOLS: Tool[] = ["arrow", "line", "rect", "ellipse", "inset", "crop", "measure", "region_adjust", "erase", "clone"];

export type Pt = { x: number; y: number };

type Drag =
  | { mode: "move"; start: Pt; originals: Layer[] }
  | { mode: "handle"; layer: Layer; which: "start" | "end" | "corner" }
  | { mode: "draw"; start: Pt; end: Pt };

interface Props {
  image: Pixels;
  zoom: number;
  layers: Layer[];
  calibration: Calibration | null;
  selectedIds: string[];
  tool: Tool;
  /** 스페이스를 누르고 있거나 손 도구: 캔버스는 누르기를 받지 않고 바깥 칸이 화면을 옮긴다. */
  panning: boolean;
  cloneSource: Box | null;
  measured: Record<string, Box>;
  onMeasure: (id: string, box: Box) => void;
  onSelect: (ids: string[]) => void;
  /** 끄는 동안(final=false)은 기록 없이, 놓을 때(final=true) 실행 취소 기록 하나. */
  onLayers: (changed: Layer[], final: boolean) => void;
  onDrawn: (tool: Tool, start: Pt, end: Pt) => void;
  onClick: (tool: Tool, at: Pt) => void;
  onHover: (at: Pt | null) => void;
}

const box = (a: Pt, b: Pt) => ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y) });

/** 가운데 캔버스: 편집한 픽셀(canvas) + 레이어(SVG) + 고르기 · 끌기 · 그리기. */
export function Stage(props: Props) {
  const { image, zoom, layers, calibration, selectedIds, tool, panning, cloneSource, measured, onMeasure, onSelect, onLayers, onDrawn, onClick, onHover } = props;
  const canvas = useRef<HTMLCanvasElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const { width: W, height: H } = image;
  const needsUrl = layers.some((l) => l.kind === "inset") || tool === "inset";

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    c.width = W;
    c.height = H;
    c.getContext("2d")!.putImageData(new ImageData(new Uint8ClampedArray(image.data), W, H), 0, 0);
    // 확대 삽입은 지금 그림을 그대로 잘라 보여 준다(있을 때만 만듦: 큰 그림에서 느려서)
    setUrl(needsUrl ? c.toDataURL("image/png") : null);
  }, [image, W, H, needsUrl]);

  /** 화면 좌표 → 그림 픽셀 좌표. */
  const toImage = (e: PointerEvent): Pt => {
    const r = svg.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * W, y: ((e.clientY - r.top) / r.height) * H };
  };
  const tolerance = 6 / zoom;
  const selected = layers.filter((l) => selectedIds.includes(l.id));
  const single = selected.length === 1 ? selected[0] : null;

  const down = (e: PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const p = toImage(e);
    (e.target as Element).setPointerCapture?.(e.pointerId);
    const handle = (e.target as SVGElement).dataset?.handle as "start" | "end" | "corner" | undefined;
    if (tool === "select") {
      if (handle && single) return setDrag({ mode: "handle", layer: single, which: handle });
      const hit = hitLayer(layers, p, calibration, tolerance, measured);
      if (e.shiftKey) {
        if (hit) onSelect(selectedIds.includes(hit.id) ? selectedIds.filter((id) => id !== hit.id) : [...selectedIds, hit.id]);
        return;
      }
      if (!hit) return onSelect([]);
      const ids = selectedIds.includes(hit.id) ? selectedIds : [hit.id];
      onSelect(ids);
      setDrag({ mode: "move", start: p, originals: layers.filter((l) => ids.includes(l.id)) });
      return;
    }
    if (DRAG_TOOLS.includes(tool) && !(tool === "clone" && cloneSource)) return setDrag({ mode: "draw", start: p, end: p });
    onClick(tool, p);
  };

  const move = (e: PointerEvent<SVGSVGElement>) => {
    const p = toImage(e);
    onHover(p);
    if (!drag) return;
    if (drag.mode === "draw") return setDrag({ ...drag, end: p });
    if (drag.mode === "move") return onLayers(drag.originals.map((l) => shiftLayer(l, p.x - drag.start.x, p.y - drag.start.y)), false);
    const l = drag.layer;
    if ((l.kind === "line" || l.kind === "arrow") && drag.which !== "corner") {
      onLayers([drag.which === "start" ? { ...l, x1: p.x, y1: p.y } : { ...l, x2: p.x, y2: p.y }], false);
    } else if (l.kind === "rect" || l.kind === "ellipse") {
      onLayers([{ ...l, w: Math.max(1, p.x - l.x), h: Math.max(1, p.y - l.y) }], false);
    } else if (l.kind === "inset") {
      onLayers([{ ...l, w: Math.max(4, p.x - l.x) }], false);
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
    onLayers([], true);
  };

  const hs = 5 / zoom; // 손잡이 크기(화면 5px)
  const drawing = drag?.mode === "draw" ? drag : null;
  const handleRect = (key: string, x: number, y: number, cursor: string) => (
    <rect data-handle={key} x={x - hs} y={y - hs} width={hs * 2} height={hs * 2} fill="#ffffff" stroke="#4fb3ff" strokeWidth={1 / zoom} style={{ cursor }} />
  );
  const imageInfo = url ? { url, width: W, height: H } : null;

  return (
    <div className="relative" style={{ width: W * zoom, height: H * zoom }}>
      <canvas ref={canvas} className="absolute inset-0 h-full w-full" style={{ imageRendering: zoom >= 2 ? "pixelated" : "auto" }} />
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 h-full w-full touch-none select-none"
        style={{ cursor: tool === "select" ? "default" : tool === "eyedropper" ? "copy" : "crosshair", pointerEvents: panning ? "none" : "auto" }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={() => onHover(null)}>
        {layers.map((l) => <LayerShape key={l.id} layer={l} calibration={calibration} image={imageInfo} onMeasure={onMeasure} />)}
        {selected.map((l) => {
          const b = layerBox(l, calibration, measured);
          return <rect key={l.id} x={b.x} y={b.y} width={b.w} height={b.h} fill="none" stroke="#4fb3ff" strokeWidth={1 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />;
        })}
        {single && tool === "select" && (single.kind === "line" || single.kind === "arrow") ? (
          <>{handleRect("start", single.x1, single.y1, "move")}{handleRect("end", single.x2, single.y2, "move")}</>
        ) : null}
        {single && tool === "select" && (single.kind === "rect" || single.kind === "ellipse") ? handleRect("corner", single.x + single.w, single.y + single.h, "nwse-resize") : null}
        {single && tool === "select" && single.kind === "inset" ? (() => { const b = insetBox(single); return handleRect("corner", b.x + b.w, b.y + b.h, "nwse-resize"); })() : null}
        {cloneSource ? <rect x={cloneSource.x} y={cloneSource.y} width={cloneSource.w} height={cloneSource.h} fill="none" stroke="#f2a65a" strokeWidth={2 / zoom} strokeDasharray={`${6 / zoom} ${4 / zoom}`} pointerEvents="none" /> : null}
        {drawing ? (
          ["line", "arrow", "measure"].includes(tool) ? (
            <line x1={drawing.start.x} y1={drawing.start.y} x2={drawing.end.x} y2={drawing.end.y} stroke="#4fb3ff" strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          ) : (
            <rect {...(({ x, y, w, h }) => ({ x, y, width: w, height: h }))(box(drawing.start, drawing.end))} fill={tool === "crop" ? "rgba(79,179,255,0.08)" : "none"}
              stroke={tool === "crop" || tool === "inset" ? "#4fb3ff" : "#f2a65a"} strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          )
        ) : null}
      </svg>
    </div>
  );
}

export { box as dragBox };
