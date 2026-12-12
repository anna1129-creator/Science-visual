"use client";

import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { constrain, hitLayer, insetBox, layerBox, shiftLayer, snapDelta, snapLines, unionBox, type Box } from "./geometry";
import { LayerShape } from "./LayerShape";
import { anchors, formatPath, moveNode, nearestSegment, parsePath, splitSegment, toggleSmooth, type NodePart, type Seg } from "./pathData";
import type { Pixels } from "./pixels";
import { FONTS, LINE_HEIGHT, textSize } from "./textSize";
import { HANDLES, scaleFromHandle, transformLayer, type HandleName } from "./transform";
import { anchorPoint, dependentPoint, withGroups, type LinkStatus } from "./links";
import { inBox } from "./pick";
import type { Calibration, Layer, Link, PathLayer, TextLayer } from "./types";

export type Tool =
  | "select" | "hand" | "text" | "label" | "arrow" | "line" | "rect" | "ellipse" | "shape" | "pen" | "scale_bar" | "inset"
  | "crop" | "measure" | "eyedropper" | "region_adjust" | "erase" | "clone";

/** 끌어서 그리는 도구(시작점 → 끝점). 펜은 눌러서 점을 하나씩, 나머지는 한 번 누르기. */
export const DRAG_TOOLS: Tool[] = ["arrow", "line", "rect", "ellipse", "shape", "inset", "crop", "measure", "region_adjust", "erase", "clone"];
const ANGLE_TOOLS: Tool[] = ["arrow", "line", "measure"];

export type Pt = { x: number; y: number };
/** 점 고치기 중인 패스와 고른 점(조각 번호). */
export type NodeEdit = { id: string; node: number | null };

type Drag =
  | { mode: "move"; start: Pt; originals: Layer[]; box: Box | null; xs: number[]; ys: number[] }
  | { mode: "handle"; layer: Layer; which: "start" | "end" | "corner" }
  | { mode: "scale"; handle: HandleName; box: Box; off: Pt; originals: Layer[] }
  | { mode: "rotate"; center: Pt; from: number; originals: Layer[] }
  | { mode: "node"; layer: PathLayer; segs: Seg[]; i: number; part: NodePart }
  /** 끌어서 여러 개 고르기. base 는 Shift 로 이어 고를 때 이미 고른 것, click 은 안 끌고 놓았을 때 고를 것. */
  | { mode: "marquee"; start: Pt; end: Pt; base: string[]; click: string[] }
  | { mode: "draw"; start: Pt; end: Pt };

interface Props {
  image: Pixels;
  zoom: number;
  layers: Layer[];
  /** 장면 하나만 열었을 때 나머지 요소(흐리게 보이기만 하고 잡히지 않음). */
  ghost?: Layer[];
  calibration: Calibration | null;
  selectedIds: string[];
  tool: Tool;
  /** 스페이스를 누르고 있거나 손 도구, 또는 AI 제안 미리 보기: 캔버스는 누르기를 받지 않는다. */
  panning: boolean;
  cloneSource: Box | null;
  /** 캔버스에서 바로 고치는 글자 레이어. */
  editingId: string | null;
  nodeEdit: NodeEdit | null;
  /** 요소 사이 연결과 상태(끊어진 것은 빨갛게). */
  links: Link[];
  statuses: Record<string, LinkStatus>;
  onSelect: (ids: string[]) => void;
  /** 끄는 동안(final=false)은 기록 없이, 놓을 때(final=true) 실행 취소 기록 하나. */
  onLayers: (changed: Layer[], final: boolean) => void;
  onDrawn: (tool: Tool, start: Pt, end: Pt) => void;
  onClick: (tool: Tool, at: Pt) => void;
  onHover: (at: Pt | null) => void;
  onEditText: (id: string | null) => void;
  /** 점 고치기 시작 · 점 고르기 · 끝(null). 네모 · 동그라미 · 선이면 부른 쪽에서 패스로 바꾼다. */
  onNodeEdit: (edit: NodeEdit | null) => void;
  /** 펜으로 다 찍음. */
  onPen: (points: Pt[], closed: boolean) => void;
}

const box = (a: Pt, b: Pt) => ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y) });
const GUIDE = "#ff3db8";
const BLUE = "#4fb3ff";
const CURSORS: Record<HandleName, string> = { nw: "nwse-resize", se: "nwse-resize", ne: "nesw-resize", sw: "nesw-resize", n: "ns-resize", s: "ns-resize", e: "ew-resize", w: "ew-resize" };
const angle = (c: Pt, p: Pt) => (Math.atan2(p.y - c.y, p.x - c.x) * 180) / Math.PI;

/** 캔버스 위에서 바로 글자 고치기(포토샵처럼). Esc · Ctrl+Enter · 바깥 누르기로 끝. */
function TextEditor({ layer, zoom, onChange, onDone }: { layer: TextLayer; zoom: number; onChange: (text: string) => void; onDone: () => void }) {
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
  const width = (textSize(layer).w + layer.size) * zoom;
  return (
    <textarea ref={ref} value={layer.text} spellCheck={false} maxLength={500} aria-label="text"
      onChange={(e) => onChange(e.target.value)} onBlur={onDone}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Escape" || (e.key === "Enter" && (e.ctrlKey || e.metaKey))) onDone();
      }}
      className="absolute z-10 resize-none overflow-hidden border border-dashed border-accent bg-transparent p-0 outline-none"
      style={{
        left: layer.x * zoom, top: layer.y * zoom, width, height: lines.length * layer.size * LINE_HEIGHT * zoom + 4,
        fontSize: layer.size * zoom, lineHeight: LINE_HEIGHT, fontFamily: FONTS[layer.font ?? "sans"], fontWeight: layer.bold ? 700 : 400,
        fontStyle: layer.italic ? "italic" : "normal", color: layer.color, background: layer.background ?? "transparent", whiteSpace: "pre",
        caretColor: layer.color, transform: layer.rotation ? `rotate(${layer.rotation}deg)` : undefined, transformOrigin: "0 0",
      }} />
  );
}

/**
 * 가운데 캔버스: 편집한 픽셀(canvas) + 레이어(SVG).
 * 고르기 · 옮기기 · 크기 바꾸기(손잡이 8개) · 돌리기(위 동그라미) · 점 고치기(두 번 누르기) · 펜 · 그리기 · 맞춤선 · 글자 바로 고치기.
 */
export function Stage(props: Props) {
  const { image, zoom, layers, ghost, calibration, selectedIds, tool, panning, cloneSource, editingId, nodeEdit, links, statuses,
    onSelect, onLayers, onDrawn, onClick, onHover, onEditText, onNodeEdit, onPen } = props;
  const canvas = useRef<HTMLCanvasElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [guides, setGuides] = useState<{ vx: number | null; hy: number | null }>({ vx: null, hy: null });
  const [url, setUrl] = useState<string | null>(null);
  const [pen, setPen] = useState<Pt[]>([]);
  const [cursor, setCursor] = useState<Pt | null>(null);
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

  // 도구를 바꾸면 찍던 펜 점은 버린다
  useEffect(() => setPen([]), [tool]);
  const finishPen = (closed: boolean) => {
    // 두 번 누르기는 같은 자리에 점을 두 번 찍으므로 겹친 점은 하나로
    const pts = pen.filter((p, i) => i === 0 || Math.hypot(p.x - pen[i - 1].x, p.y - pen[i - 1].y) * zoom > 2);
    setPen([]);
    if (pts.length >= 2) onPen(pts, closed && pts.length >= 3);
  };
  useEffect(() => {
    if (!pen.length) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Enter") {
        e.preventDefault();
        finishPen(false);
      } else if (e.key === "Escape") setPen([]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  /** 화면 좌표 → 그림 픽셀 좌표. */
  const toImage = (e: PointerEvent | React.MouseEvent): Pt => {
    const r = svg.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * W, y: ((e.clientY - r.top) / r.height) * H };
  };
  const tolerance = 6 / zoom;
  const chosen = useMemo(() => new Set(selectedIds), [selectedIds]);
  const selected = useMemo(() => layers.filter((l) => chosen.has(l.id)), [layers, chosen]);
  const single = selected.length === 1 ? selected[0] : null;
  const editing = layers.find((l): l is TextLayer => l.id === editingId && l.kind === "text") ?? null;
  const nodeLayer = nodeEdit ? (layers.find((l): l is PathLayer => l.id === nodeEdit.id && l.kind === "path") ?? null) : null;
  const frame = selected.length ? unionBox(selected.map((l) => layerBox(l, calibration))) : null;
  /** 누른 요소. 속이 빈 모양은 선 위만 잡히지만, 이미 골라 둔 하나는 상자 안쪽을 눌러도 그것으로 본다. */
  const pick = (p: Pt): Layer | null => {
    const hit = hitLayer(layers, p, calibration, tolerance);
    if (hit || single?.kind !== "path" || single.locked || !frame) return hit;
    return p.x >= frame.x && p.x <= frame.x + frame.w && p.y >= frame.y && p.y <= frame.y + frame.h ? single : null;
  };
  const ends = single && (single.kind === "line" || single.kind === "arrow" || single.kind === "inset");
  const showFrame = tool === "select" && !editing && !nodeLayer && frame && !ends && !drag?.mode.startsWith("draw");

  const startMove = (p: Pt, ids: string[]) => {
    const moving = new Set(ids);
    const originals = layers.filter((l) => moving.has(l.id));
    const others = layers.filter((l) => l.visible && !moving.has(l.id)).map((l) => layerBox(l, calibration));
    const { xs, ys } = snapLines(others, W, H);
    setDrag({ mode: "move", start: p, originals, box: unionBox(originals.map((l) => layerBox(l, calibration))), xs, ys });
  };

  const down = (e: PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    e.preventDefault(); // 글자 입력 칸의 포커스를 빼앗지 않게
    const p = toImage(e);
    (e.target as Element).setPointerCapture?.(e.pointerId);
    const data = (e.target as SVGElement).dataset ?? {};
    if (nodeLayer && data.node) {
      const [i, part] = data.node.split(":");
      onNodeEdit({ id: nodeLayer.id, node: Number(i) });
      return setDrag({ mode: "node", layer: nodeLayer, segs: parsePath(nodeLayer.d), i: Number(i), part: part as NodePart });
    }
    if (tool === "select") {
      if (data.frame && frame && selected.length) {
        if (data.frame === "rot") {
          const center = { x: frame.x + frame.w / 2, y: frame.y + frame.h / 2 };
          return setDrag({ mode: "rotate", center, from: angle(center, p), originals: selected });
        }
        const [hx, hy] = HANDLES[data.frame as HandleName];
        const off = { x: p.x - (frame.x + frame.w * hx), y: p.y - (frame.y + frame.h * hy) }; // 손잡이를 잡은 자리만큼 튀지 않게
        return setDrag({ mode: "scale", handle: data.frame as HandleName, box: frame, off, originals: selected });
      }
      const handle = data.handle as "start" | "end" | "corner" | undefined;
      if (handle && single) return setDrag({ mode: "handle", layer: single, which: handle });
      const hit = pick(p);
      if (nodeLayer && hit?.id !== nodeLayer.id) onNodeEdit(null);
      if (nodeLayer && hit?.id === nodeLayer.id) return;
      // 묶인 요소는 묶음 전체를(Alt 를 누르면 그 하나만)
      const picked = hit ? (e.altKey ? [hit.id] : withGroups([hit.id], layers)) : [];
      // 빈 곳, 그림을 거의 덮는 바탕(아직 안 고른 것), 또는 Ctrl 을 누른 채 끌면 네모 안의 요소를 모두 고른다
      const under = hit ? layerBox(hit, calibration) : null;
      const backdrop = under !== null && under.w * under.h > W * H * 0.4 && !chosen.has(hit!.id);
      if (!hit || backdrop || e.ctrlKey || e.metaKey) {
        const base = e.shiftKey ? selectedIds : [];
        return setDrag({ mode: "marquee", start: p, end: p, base, click: [...new Set([...base, ...picked])] });
      }
      if (e.shiftKey) {
        if (hit) onSelect(selectedIds.includes(hit.id) ? selectedIds.filter((id) => !picked.includes(id)) : [...new Set([...selectedIds, ...picked])]);
        return;
      }
      const ids = selectedIds.includes(hit.id) && !e.altKey ? selectedIds : picked;
      onSelect(ids);
      return startMove(p, ids);
    }
    if (tool === "pen") {
      const first = pen[0];
      if (first && pen.length >= 3 && Math.hypot(p.x - first.x, p.y - first.y) <= 8 / zoom) return finishPen(true);
      const last = pen[pen.length - 1];
      return setPen([...pen, last && e.shiftKey ? constrain(last, p, "angle") : p]);
    }
    if (tool === "text") {
      // 글자 도구로 있는 글자를 누르면 새로 만들지 않고 그 글자를 고친다
      const hit = hitLayer(layers, p, calibration, tolerance);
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
    if (tool === "pen" && pen.length) setCursor(e.shiftKey ? constrain(pen[pen.length - 1], p, "angle") : p);
    if (!drag) return;
    if (drag.mode === "marquee") return setDrag({ ...drag, end: p });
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
    if (drag.mode === "scale") {
      const change = scaleFromHandle(drag.box, drag.handle, { x: p.x - drag.off.x, y: p.y - drag.off.y }, e.shiftKey, e.altKey);
      return onLayers(drag.originals.map((l) => transformLayer(l, change)), false);
    }
    if (drag.mode === "rotate") {
      let deg = angle(drag.center, p) - drag.from;
      if (e.shiftKey) deg = Math.round(deg / 15) * 15;
      return onLayers(drag.originals.map((l) => transformLayer(l, { kind: "rotate", cx: drag.center.x, cy: drag.center.y, deg })), false);
    }
    if (drag.mode === "node") {
      return onLayers([{ ...drag.layer, d: formatPath(moveNode(drag.segs, drag.i, drag.part, p)) }], false);
    }
    const l = drag.layer;
    if ((l.kind === "line" || l.kind === "arrow") && drag.which !== "corner") {
      const anchor = drag.which === "start" ? { x: l.x2, y: l.y2 } : { x: l.x1, y: l.y1 };
      const q = e.shiftKey ? constrain(anchor, p, "angle") : p;
      onLayers([drag.which === "start" ? { ...l, x1: q.x, y1: q.y } : { ...l, x2: q.x, y2: q.y }], false);
    } else if (l.kind === "inset") {
      onLayers([{ ...l, w: Math.max(4, p.x - l.x) }], false);
    }
  };

  const up = (e: PointerEvent<SVGSVGElement>) => {
    if (!drag) return;
    const p = toImage(e);
    setDrag(null);
    setGuides({ vx: null, hy: null });
    if (drag.mode === "marquee") {
      const moved = Math.hypot(p.x - drag.start.x, p.y - drag.start.y) * zoom >= 4;
      return onSelect(moved ? [...new Set([...drag.base, ...inBox(layers, box(drag.start, p), calibration)])] : drag.click);
    }
    if (drag.mode === "draw") {
      const end = drawEnd(drag.start, p, e.shiftKey);
      const moved = Math.hypot(end.x - drag.start.x, end.y - drag.start.y) * zoom;
      if (moved >= 4) onDrawn(tool, drag.start, end);
      return;
    }
    onLayers([], true);
  };

  /** 한 번에 바꾸고 실행 취소 기록 하나(점 넣기 · 모난 점 ↔ 부드러운 점). */
  const commitPath = (layer: PathLayer, segs: Seg[]) => {
    onLayers([{ ...layer, d: formatPath(segs) }], false);
    onLayers([], true);
  };

  const doubleClick = (e: React.MouseEvent<SVGSVGElement>) => {
    const p = toImage(e);
    if (tool === "pen") return finishPen(false);
    if (nodeLayer) {
      const segs = parsePath(nodeLayer.d);
      const data = (e.target as SVGElement).dataset ?? {};
      if (data.node?.endsWith(":anchor")) return commitPath(nodeLayer, toggleSmooth(segs, Number(data.node.split(":")[0])));
      const near = nearestSegment(segs, p);
      if (near && near.d <= tolerance * 2) {
        commitPath(nodeLayer, splitSegment(segs, near.i, near.t));
        return onNodeEdit({ id: nodeLayer.id, node: near.i });
      }
      return onNodeEdit(null);
    }
    const hit = pick(p);
    if (hit?.kind === "text") {
      onSelect([hit.id]);
      onEditText(hit.id);
    } else if (hit && (hit.kind === "path" || hit.kind === "rect" || hit.kind === "ellipse" || hit.kind === "line")) {
      onSelect([hit.id]);
      onNodeEdit({ id: hit.id, node: null });
    }
  };

  const hs = 5 / zoom; // 손잡이 크기(화면 5px)
  const drawing = drag?.mode === "draw" ? drag : null;
  const handleRect = (key: string, x: number, y: number, cursor: string) => (
    <rect key={key} data-handle={key} x={x - hs} y={y - hs} width={hs * 2} height={hs * 2} fill="#ffffff" stroke={BLUE} strokeWidth={1 / zoom} style={{ cursor }} />
  );
  const imageInfo = useMemo(() => (url ? { url, width: W, height: H } : null), [url, W, H]);
  const showHandles = single && tool === "select" && !editing && !nodeLayer;

  /** 점 고치기 화면: 끝점(네모) · 조절점(동그라미)과 이어진 선. */
  const nodeHandles = () => {
    if (!nodeLayer) return null;
    const segs = parsePath(nodeLayer.d);
    const out: React.ReactNode[] = [<path key="outline" d={nodeLayer.d} fill="none" stroke={BLUE} strokeWidth={1.5 / zoom} pointerEvents="none" />];
    let prev: Pt | null = null;
    let start: Pt | null = null;
    segs.forEach((s, i) => {
      if (s.c === "Z") {
        prev = start;
        return;
      }
      const a = { x: s.p[s.p.length - 2], y: s.p[s.p.length - 1] };
      if (s.c === "C" && prev) {
        const from: Pt = prev;
        out.push(<line key={`l1${i}`} x1={from.x} y1={from.y} x2={s.p[0]} y2={s.p[1]} stroke={BLUE} strokeWidth={1 / zoom} pointerEvents="none" />);
        out.push(<line key={`l2${i}`} x1={a.x} y1={a.y} x2={s.p[2]} y2={s.p[3]} stroke={BLUE} strokeWidth={1 / zoom} pointerEvents="none" />);
        out.push(<circle key={`c1${i}`} data-node={`${i}:c1`} cx={s.p[0]} cy={s.p[1]} r={hs * 0.8} fill={BLUE} style={{ cursor: "move" }} />);
        out.push(<circle key={`c2${i}`} data-node={`${i}:c2`} cx={s.p[2]} cy={s.p[3]} r={hs * 0.8} fill={BLUE} style={{ cursor: "move" }} />);
      }
      if (s.c === "M") start = a;
      prev = a;
    });
    for (const i of anchors(segs)) {
      const s = segs[i];
      const on = nodeEdit?.node === i;
      out.push(<rect key={`a${i}`} data-node={`${i}:anchor`} x={s.p[s.p.length - 2] - hs} y={s.p[s.p.length - 1] - hs} width={hs * 2} height={hs * 2}
        fill={on ? BLUE : "#ffffff"} stroke={BLUE} strokeWidth={1 / zoom} style={{ cursor: "move" }} />);
    }
    return out;
  };

  /** 연결 표시: 끊어진 것은 빨간 점선(딸린 점 → 붙어야 할 자리)과 빨간 테두리, 고른 요소의 연결은 작은 점. */
  const linkMarks = () => {
    const ctx = { cal: calibration };
    const RED = "#ff4d4f";
    return links.map((k) => {
      const status = statuses[k.id] ?? "ok";
      const from = layers.find((l) => l.id === k.from), to = layers.find((l) => l.id === k.to);
      if (!from) return null;
      const p = dependentPoint(from, k.end, ctx);
      const a = to ? anchorPoint(to, k, ctx) : null;
      if (status === "ok") {
        if (!a || !(selectedIds.includes(k.from) || selectedIds.includes(k.to))) return null;
        return <circle key={k.id} cx={a.x} cy={a.y} r={3.5 / zoom} fill="#3ecf8e" stroke="#ffffff" strokeWidth={1 / zoom} pointerEvents="none" />;
      }
      const b = layerBox(from, calibration);
      return (
        <g key={k.id} pointerEvents="none">
          <rect x={b.x - 3 / zoom} y={b.y - 3 / zoom} width={b.w + 6 / zoom} height={b.h + 6 / zoom} fill="none" stroke={RED} strokeWidth={2 / zoom} strokeDasharray={`${5 / zoom} ${3 / zoom}`} />
          {a ? <line x1={p.x} y1={p.y} x2={a.x} y2={a.y} stroke={RED} strokeWidth={1.5 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} /> : null}
          {a ? <circle cx={a.x} cy={a.y} r={4 / zoom} fill="none" stroke={RED} strokeWidth={2 / zoom} /> : null}
          <circle cx={p.x} cy={p.y} r={3 / zoom} fill={RED} />
        </g>
      );
    });
  };

  const frameHandles = () => {
    if (!showFrame || !frame) return null;
    const top = { x: frame.x + frame.w / 2, y: frame.y };
    const knob = { x: top.x, y: top.y - 24 / zoom };
    // 작은 요소는 손잡이에 가려지므로, 손잡이를 바깥으로 빼고 가운데 손잡이는 숨긴다
    const small = { x: frame.w * zoom < 48, y: frame.h * zoom < 48 };
    return (
      <>
        <rect x={frame.x} y={frame.y} width={frame.w} height={frame.h} fill="none" stroke={BLUE} strokeWidth={1.2 / zoom} pointerEvents="none" />
        <line x1={top.x} y1={top.y} x2={knob.x} y2={knob.y} stroke={BLUE} strokeWidth={1 / zoom} pointerEvents="none" />
        <circle data-frame="rot" cx={knob.x} cy={knob.y} r={hs * 1.1} fill="#ffffff" stroke={BLUE} strokeWidth={1 / zoom} style={{ cursor: "grab" }} />
        {(Object.keys(HANDLES) as HandleName[]).map((k) => {
          const [hx, hy] = HANDLES[k];
          if ((hx === 0.5 && small.x) || (hy === 0.5 && small.y)) return null;
          const dx = small.x || small.y ? (hx - 0.5) * 2 * hs : 0, dy = small.x || small.y ? (hy - 0.5) * 2 * hs : 0;
          return <rect key={k} data-frame={k} x={frame.x + frame.w * hx + dx - hs} y={frame.y + frame.h * hy + dy - hs} width={hs * 2} height={hs * 2}
            fill="#ffffff" stroke={BLUE} strokeWidth={1 / zoom} style={{ cursor: CURSORS[k] }} />;
        })}
      </>
    );
  };

  return (
    <div className="relative" style={{ width: W * zoom, height: H * zoom }}>
      <canvas ref={canvas} className="absolute inset-0 h-full w-full" style={{ imageRendering: zoom >= 2 ? "pixelated" : "auto" }} />
      <svg ref={svg} textRendering="geometricPrecision" viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 h-full w-full touch-none select-none overflow-visible"
        style={{ cursor: tool === "select" ? "default" : tool === "eyedropper" ? "copy" : tool === "text" ? "text" : "crosshair", pointerEvents: panning ? "none" : "auto" }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={() => { onHover(null); setCursor(null); }} onDoubleClick={doubleClick}>
        {/* 그림 밖으로 나간 부분은 내보낼 때처럼 잘라 보이고, 손잡이는 밖에서도 잡을 수 있게 둔다 */}
        <clipPath id="ie-canvas"><rect width={W} height={H} /></clipPath>
        <g clipPath="url(#ie-canvas)">
          {ghost?.length ? <g opacity={0.12} pointerEvents="none">{ghost.map((l) => <LayerShape key={l.id} layer={l} calibration={calibration} />)}</g> : null}
          {layers.map((l) => (l.id === editing?.id ? null : <LayerShape key={l.id} layer={l} calibration={calibration} image={imageInfo} />))}
        </g>
        {selected.length > 1 || showFrame ? null : selected.map((l) => {
          if (l.id === editing?.id || l.id === nodeLayer?.id) return null;
          const b = layerBox(l, calibration);
          return <rect key={l.id} x={b.x} y={b.y} width={b.w} height={b.h} fill="none" stroke={BLUE} strokeWidth={1 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />;
        })}
        {drag?.mode === "marquee" ? (
          <rect {...(({ x, y, w, h }) => ({ x, y, width: w, height: h }))(box(drag.start, drag.end))} fill="rgba(79,179,255,0.12)" stroke={BLUE} strokeWidth={1 / zoom} pointerEvents="none" />
        ) : null}
        {linkMarks()}
        {frameHandles()}
        {showHandles && (single.kind === "line" || single.kind === "arrow") ? (
          <>{handleRect("start", single.x1, single.y1, "move")}{handleRect("end", single.x2, single.y2, "move")}</>
        ) : null}
        {showHandles && single.kind === "inset" ? (() => { const b = insetBox(single); return handleRect("corner", b.x + b.w, b.y + b.h, "nwse-resize"); })() : null}
        {nodeHandles()}
        {pen.length ? (
          <>
            <polyline points={[...pen, ...(cursor ? [cursor] : [])].map((q) => `${q.x},${q.y}`).join(" ")} fill="none" stroke={BLUE} strokeWidth={1.5 / zoom} pointerEvents="none" />
            {pen.map((q, i) => <rect key={i} x={q.x - hs * 0.8} y={q.y - hs * 0.8} width={hs * 1.6} height={hs * 1.6} fill={i === 0 ? BLUE : "#ffffff"} stroke={BLUE} strokeWidth={1 / zoom} pointerEvents="none" />)}
          </>
        ) : null}
        {guides.vx !== null ? <line x1={guides.vx} x2={guides.vx} y1={0} y2={H} stroke={GUIDE} strokeWidth={1 / zoom} pointerEvents="none" /> : null}
        {guides.hy !== null ? <line x1={0} x2={W} y1={guides.hy} y2={guides.hy} stroke={GUIDE} strokeWidth={1 / zoom} pointerEvents="none" /> : null}
        {cloneSource ? <rect x={cloneSource.x} y={cloneSource.y} width={cloneSource.w} height={cloneSource.h} fill="none" stroke="#f2a65a" strokeWidth={2 / zoom} strokeDasharray={`${6 / zoom} ${4 / zoom}`} pointerEvents="none" /> : null}
        {drawing ? (
          ANGLE_TOOLS.includes(tool) ? (
            <line x1={drawing.start.x} y1={drawing.start.y} x2={drawing.end.x} y2={drawing.end.y} stroke={BLUE} strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          ) : (
            <rect {...(({ x, y, w, h }) => ({ x, y, width: w, height: h }))(box(drawing.start, drawing.end))} fill={tool === "crop" ? "rgba(79,179,255,0.08)" : "none"}
              stroke={tool === "crop" || tool === "inset" ? BLUE : "#f2a65a"} strokeWidth={2 / zoom} strokeDasharray={`${4 / zoom} ${3 / zoom}`} pointerEvents="none" />
          )
        ) : null}
      </svg>
      {editing ? (
        <TextEditor layer={editing} zoom={zoom}
          onChange={(text) => onLayers([{ ...editing, text }], false)} onDone={() => onEditText(null)} />
      ) : null}
    </div>
  );
}

export { box as dragBox };
