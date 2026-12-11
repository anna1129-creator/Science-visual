"use client";

import { useEffect, useRef, useState, type PointerEvent } from "react";
import { constrain, hitLayer, insetBox, layerBox, shiftLayer, snapDelta, snapLines, unionBox, type Box } from "./geometry";
import { FONTS, LayerShape } from "./LayerShape";
import type { Pixels } from "./pixels";
import type { Calibration, Layer, TextLayer } from "./types";

export type Tool =
  | "select" | "hand" | "text" | "label" | "arrow" | "line" | "rect" | "ellipse" | "scale_bar" | "inset"
  | "crop" | "measure" | "eyedropper" | "region_adjust" | "erase" | "clone";

/** 끌어서 그리는 도구(시작점 → 끝점). 나머지는 한 번 누르기. */
export const DRAG_TOOLS: Tool[] = ["arrow", "line", "rect", "ellipse", "inset", "crop", "measure", "region_adjust", "erase", "clone"];
const ANGLE_TOOLS: Tool[] = ["arrow", "line", "measure"];

export type Pt = { x: number; y: number };

type Drag =
  | { mode: "move"; start: Pt; originals: Layer[]; box: Box | null; xs: number[]; ys: number[] }
  | { mode: "handle"; layer: Layer; which: "start" | "end" | "corner" }
  | { mode: "draw"; start: Pt; end: Pt };

interface Props {
  image: Pixels;
  zoom: number;
  layers: Layer[];
  calibration: Calibration | null;
  selectedIds: string[];
  tool: Tool;
  /** 스페이스를 누르고 있거나 손 도구, 또는 AI 제안 미리 보기: 캔버스는 누르기를 받지 않는다. */
  panning: boolean;
  cloneSource: Box | null;
  measured: Record<string, Box>;
  /** 캔버스에서 바로 고치는 글자 레이어. */
  editingId: string | null;
  onMeasure: (id: string, box: Box) => void;
  onSelect: (ids: string[]) => void;
  /** 끄는 동안(final=false)은 기록 없이, 놓을 때(final=true) 실행 취소 기록 하나. */
  onLayers: (changed: Layer[], final: boolean) => void;
  onDrawn: (tool: Tool, start: Pt, end: Pt) => void;
  onClick: (tool: Tool, at: Pt) => void;
  onHover: (at: Pt | null) => void;
  onEditText: (id: string | null) => void;
}

const box = (a: Pt, b: Pt) => ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y) });
const GUIDE = "#ff3db8";

/** 캔버스 위에서 바로 글자 고치기(포토샵처럼). Esc · Ctrl+Enter · 바깥 누르기로 끝. */
function TextEditor({ layer, zoom, measured, onChange, onDone }: { layer: TextLayer; zoom: number; measured?: Box; onChange: (text: string) => void; onDone: () => void }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    // 누른 직후 브라우저가 포커스를 캔버스 밖으로 옮기므로 한 박자 뒤에 잡는다
    const frame = requestAnimationFrame(() => {
      ref.current?.focus();
      ref.current?.select();
    });
    return () => cancelAnimationFrame(frame);
  }, [layer.id]);
  const lines = layer.text.split("\n");
  const longest = Math.max(...lines.map((l) => l.length), 2);
  const width = Math.max((measured?.w ?? 0) * zoom, longest * layer.size * zoom * 0.62) + layer.size * zoom;
  return (
    <textarea ref={ref} value={layer.text} spellCheck={false} maxLength={500} aria-label="text"
      onChange={(e) => onChange(e.target.value)} onBlur={onDone}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Escape" || (e.key === "Enter" && (e.ctrlKey || e.metaKey))) onDone();
      }}
      className="absolute z-10 resize-none overflow-hidden border border-dashed border-accent bg-transparent p-0 outline-none"
      style={{
        left: layer.x * zoom, top: layer.y * zoom, width, height: lines.length * layer.size * 1.15 * zoom + 4,
        fontSize: layer.size * zoom, lineHeight: 1.15, fontFamily: FONTS[layer.font ?? "sans"], fontWeight: layer.bold ? 700 : 400,
        fontStyle: layer.italic ? "italic" : "normal", color: layer.color, background: layer.background ?? "transparent", whiteSpace: "pre",
        caretColor: layer.color,
      }} />
  );
}

/** 가운데 캔버스: 편집한 픽셀(canvas) + 레이어(SVG) + 고르기 · 끌기 · 그리기 · 맞춤선 · 글자 바로 고치기. */
export function Stage(props: Props) {
  const { image, zoom, layers, calibration, selectedIds, tool, panning, cloneSource, measured, editingId, onMeasure, onSelect, onLayers, onDrawn, onClick, onHover, onEditText } = props;
  const canvas = useRef<HTMLCanvasElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [guides, setGuides] = useState<{ vx: number | null; hy: number | null }>({ vx: null, hy: null });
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
  const toImage = (e: PointerEvent | React.MouseEvent): Pt => {
    const r = svg.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * W, y: ((e.clientY - r.top) / r.height) * H };
  };
  const tolerance = 6 / zoom;
  const selected = layers.filter((l) => selectedIds.includes(l.id));
  const single = selected.length === 1 ? selected[0] : null;
  const editing = layers.find((l): l is TextLayer => l.id === editingId && l.kind === "text") ?? null;

  const startMove = (p: Pt, ids: string[]) => {
    const originals = layers.filter((l) => ids.includes(l.id));
    const others = layers.filter((l) => l.visible && !ids.includes(l.id)).map((l) => layerBox(l, calibration, measured));
    const { xs, ys } = snapLines(others, W, H);
    setDrag({ mode: "move", start: p, originals, box: unionBox(originals.map((l) => layerBox(l, calibration, measured))), xs, ys });
  };

  const down = (e: PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    e.preventDefault(); // 글자 입력 칸의 포커스를 빼앗지 않게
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
      return startMove(p, ids);
    }
    if (tool === "text") {
      // 글자 도구로 있는 글자를 누르면 새로 만들지 않고 그 글자를 고친다
      const hit = hitLayer(layers, p, calibration, tolerance, measured);
      if (hit?.kind === "text") {
        onSelect([hit.id]);
        return onEditText(hit.id);
      }
    }
    if (DRAG_TOOLS.includes(tool) && !(tool === "clone" && cloneSource)) return setDrag({ mode: "draw", start: p, end: p });
    onClick(tool, p);
  };

  const drawEnd = (start: Pt, p: Pt, shift: boolean) =>
    !shift ? p : constrain(start, p, ANGLE_TOOLS.includes(tool) ? "angle" : "square");

  const move = (e: PointerEvent<SVGSVGElement>) => {
    const p = toImage(e);
    onHover(p);
    if (!drag) return;
    if (drag.mode === "draw") return setDrag({ ...drag, end: drawEnd(drag.start, p, e.shiftKey) });
    if (drag.mode === "move") {
      const to = e.shiftKey ? constrain(drag.start, p, "axis") : p;
      let dx = to.x - drag.start.x, dy = to.y - drag.start.y;
      let next = { vx: null as number | null, hy: null as number | null };
      // Alt 를 누르고 있으면 맞춤선 없이 자유롭게
      if (drag.box && !e.altKey) {
        const s = snapDelta(drag.box, dx, dy, drag.xs, drag.ys, tolerance);
        // Shift 로 한쪽 축만 움직일 때는 고정된 축은 붙이지 않는다
        if (!(e.shiftKey && to.x === drag.start.x)) {
          dx = s.dx;
          next = { ...next, vx: s.vx };
        }
        if (!(e.shiftKey && to.y === drag.start.y)) {
          dy = s.dy;
          next = { ...next, hy: s.hy };
        }
      }
      setGuides(next);
      return onLayers(drag.originals.map((l) => shiftLayer(l, dx, dy)), false);
    }
    const l = drag.layer;
    if ((l.kind === "line" || l.kind === "arrow") && drag.which !== "corner") {
      const anchor = drag.which === "start" ? { x: l.x2, y: l.y2 } : { x: l.x1, y: l.y1 };
      const q = e.shiftKey ? constrain(anchor, p, "angle") : p;
      onLayers([drag.which === "start" ? { ...l, x1: q.x, y1: q.y } : { ...l, x2: q.x, y2: q.y }], false);
    } else if (l.kind === "rect" || l.kind === "ellipse") {
      const q = e.shiftKey ? constrain({ x: l.x, y: l.y }, p, "square") : p;
      onLayers([{ ...l, w: Math.max(1, q.x - l.x), h: Math.max(1, q.y - l.y) }], false);
    } else if (l.kind === "inset") {
      onLayers([{ ...l, w: Math.max(4, p.x - l.x) }], false);
    }
  };

  const up = (e: PointerEvent<SVGSVGElement>) => {
    if (!drag) return;
    const p = toImage(e);
    setDrag(null);
    setGuides({ vx: null, hy: null });
    if (drag.mode === "draw") {
      const end = drawEnd(drag.start, p, e.shiftKey);
      const moved = Math.hypot(end.x - drag.start.x, end.y - drag.start.y) * zoom;
      if (moved >= 4) onDrawn(tool, drag.start, end);
      return;
    }
    onLayers([], true);
  };

  const doubleClick = (e: React.MouseEvent<SVGSVGElement>) => {
    const hit = hitLayer(layers, toImage(e), calibration, tolerance, measured);
    if (hit?.kind === "text") {
      onSelect([hit.id]);
      onEditText(hit.id);
    }
  };

  const hs = 5 / zoom; // 손잡이 크기(화면 5px)
  const drawing = drag?.mode === "draw" ? drag : null;
  const handleRect = (key: string, x: number, y: number, cursor: string) => (
    <rect data-handle={key} x={x - hs} y={y - hs} width={hs * 2} height={hs * 2} fill="#ffffff" stroke="#4fb3ff" strokeWidth={1 / zoom} style={{ cursor }} />
  );
  const imageInfo = url ? { url, width: W, height: H } : null;
  const all = selected.length > 1 ? unionBox(selected.map((l) => layerBox(l, calibration, measured))) : null;
  const showHandles = single && tool === "select" && !editing;

  return (
    <div className="relative" style={{ width: W * zoom, height: H * zoom }}>
      <canvas ref={canvas} className="absolute inset-0 h-full w-full" style={{ imageRendering: zoom >= 2 ? "pixelated" : "auto" }} />
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 h-full w-full touch-none select-none"
        style={{ cursor: tool === "select" ? "default" : tool === "eyedropper" ? "copy" : tool === "text" ? "text" : "crosshair", pointerEvents: panning ? "none" : "auto" }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={() => onHover(null)} onDoubleClick={doubleClick}>
        {layers.map((l) => (l.id === editing?.id ? null : <LayerShape key={l.id} layer={l} calibration={calibration} image={imageInfo} onMeasure={onMeasure} />))}
        {selected.map((l) => {
          if (l.id === editing?.id) return null;
          const b = layerBox(l, calibration, measured);
          return <rect key={l.id} x={b.x} y={b.y} width={b.w} height={b.h} fill="none" stroke="#4fb3ff" strokeWidth={1 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />;
        })}
        {all ? <rect x={all.x - 2 / zoom} y={all.y - 2 / zoom} width={all.w + 4 / zoom} height={all.h + 4 / zoom} fill="none" stroke="#4fb3ff" strokeWidth={1.5 / zoom} pointerEvents="none" /> : null}
        {showHandles && (single.kind === "line" || single.kind === "arrow") ? (
          <>{handleRect("start", single.x1, single.y1, "move")}{handleRect("end", single.x2, single.y2, "move")}</>
        ) : null}
        {showHandles && (single.kind === "rect" || single.kind === "ellipse") ? handleRect("corner", single.x + single.w, single.y + single.h, "nwse-resize") : null}
        {showHandles && single.kind === "inset" ? (() => { const b = insetBox(single); return handleRect("corner", b.x + b.w, b.y + b.h, "nwse-resize"); })() : null}
        {guides.vx !== null ? <line x1={guides.vx} x2={guides.vx} y1={0} y2={H} stroke={GUIDE} strokeWidth={1 / zoom} pointerEvents="none" /> : null}
        {guides.hy !== null ? <line x1={0} x2={W} y1={guides.hy} y2={guides.hy} stroke={GUIDE} strokeWidth={1 / zoom} pointerEvents="none" /> : null}
        {cloneSource ? <rect x={cloneSource.x} y={cloneSource.y} width={cloneSource.w} height={cloneSource.h} fill="none" stroke="#f2a65a" strokeWidth={2 / zoom} strokeDasharray={`${6 / zoom} ${4 / zoom}`} pointerEvents="none" /> : null}
        {drawing ? (
          ANGLE_TOOLS.includes(tool) ? (
            <line x1={drawing.start.x} y1={drawing.start.y} x2={drawing.end.x} y2={drawing.end.y} stroke="#4fb3ff" strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          ) : (
            <rect {...(({ x, y, w, h }) => ({ x, y, width: w, height: h }))(box(drawing.start, drawing.end))} fill={tool === "crop" ? "rgba(79,179,255,0.08)" : "none"}
              stroke={tool === "crop" || tool === "inset" ? "#4fb3ff" : "#f2a65a"} strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          )
        ) : null}
      </svg>
      {editing ? (
        <TextEditor layer={editing} zoom={zoom} measured={measured[editing.id]}
          onChange={(text) => onLayers([{ ...editing, text }], false)} onDone={() => onEditText(null)} />
      ) : null}
    </div>
  );
}

export { box as dragBox };
