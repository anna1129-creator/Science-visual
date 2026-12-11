"use client";

import Link from "next/link";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { Badge, Button, Notice, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { binary } from "@/lib/api/client";
import { imageDocs, projects as projectApi } from "@/lib/api/endpoints";
import type { Project } from "@/lib/api/types";
import { useVenueCatalog } from "@/features/editor/publication/publication";
import { emptyPublication } from "@/features/editor/state/defaults";
import { alignLayers, moveLayer, newId, nextPanelLetter, niceLength, shiftLayer, type Align, type Box } from "./geometry";
import { applyAdjust, applyOps, autoLevels, histogram, OpOutside, sizeAfter, type Pixels } from "./pixels";
import { dragBox, Stage, type Pt, type Tool } from "./Stage";
import { ToolIcon } from "./ToolIcon";
import {
  CONTENT_KINDS, emptySpec, isPartial, LOCKED_CONTENT, NEUTRAL, TINTS,
  type EditOp, type FontKey, type ImageDoc, type ImageEditSpec, type Layer, type Tint,
} from "./types";
import { useHistory } from "./useHistory";

const SAVE_MS = 600;
const SWATCHES = ["#000000", "#ffffff", "#e5484d", "#2f81f7", "#f5d90a", "#30a46c"];
const UNITS = ["nm", "µm", "mm", "Å", "m"];
/** 논문 글자에 자주 쓰는 기호(유니코드라 PDF · SVG 에서도 글자로 남음). */
const SYMBOLS = ["µ", "Å", "°", "±", "×", "·", "²", "³", "⁻", "¹", "₀", "₁", "₂", "₃", "α", "β", "γ", "δ", "θ", "λ", "σ", "τ", "Δ", "Ω", "→", "↔", "≈", "≤", "≥", "∼"];
const SHAPE_TOOLS: Tool[] = ["select", "hand", "text", "label", "arrow", "line", "rect", "ellipse", "scale_bar", "inset"];
const IMAGE_TOOLS: Tool[] = ["crop", "measure", "eyedropper"];
const PARTIAL_TOOLS: Tool[] = ["region_adjust", "erase", "clone"];
const KEYS: Partial<Record<string, Tool>> = { v: "select", h: "hand", t: "text", a: "arrow", l: "line", r: "rect", e: "ellipse", c: "crop", i: "eyedropper", z: "inset" };
const SHORTCUT = Object.fromEntries(Object.entries(KEYS).map(([k, v]) => [v, k.toUpperCase()])) as Partial<Record<Tool, string>>;
const ALIGNS: { how: Align; icon: string }[] = [
  { how: "left", icon: "⇤" }, { how: "hcenter", icon: "↔" }, { how: "right", icon: "⇥" },
  { how: "top", icon: "⤒" }, { how: "vcenter", icon: "↕" }, { how: "bottom", icon: "⤓" },
];
const MIN_ZOOM = 0.02;
const MAX_ZOOM = 16;
const clampZoom = (z: number) => Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z));

async function decode(buffer: ArrayBuffer): Promise<Pixels> {
  const bitmap = await createImageBitmap(new Blob([buffer], { type: "image/png" }));
  const c = document.createElement("canvas");
  c.width = bitmap.width;
  c.height = bitmap.height;
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(bitmap, 0, 0);
  const d = ctx.getImageData(0, 0, c.width, c.height);
  return { width: d.width, height: d.height, data: d.data };
}

/** 예전에 저장한 문서에는 새 칸(잠금 · 기울임 · 점선 …)이 없으니 기본값을 채운다. */
function normalize(spec: Partial<ImageEditSpec>): ImageEditSpec {
  const layers = (spec.layers ?? []).map((l): Layer => {
    const base = { ...l, locked: l.locked ?? false };
    if (base.kind === "text") return { ...base, italic: base.italic ?? false, font: base.font ?? "sans", background: base.background ?? null };
    if (base.kind === "line" || base.kind === "arrow") return { ...base, dash: base.dash ?? false, both: base.both ?? false };
    return base;
  });
  return { ...emptySpec(), ...spec, adjust: { ...NEUTRAL, ...spec.adjust }, layers };
}

const hex2 = (n: number) => n.toString(16).padStart(2, "0");

function Section({ title, children, right }: { title: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="border-b border-line px-3 py-2">
      <div className="mb-1 flex items-center gap-1 text-[12px] font-semibold">{title}<span className="ml-auto font-normal">{right}</span></div>
      <div className="flex flex-col gap-1.5">{children}</div>
    </section>
  );
}

function Slider({ label, value, min, max, step = 1, onLive, onDone }: { label: string; value: number; min: number; max: number; step?: number; onLive: (v: number) => void; onDone: () => void }) {
  return (
    <label className="flex items-center gap-2 text-[11px]">
      <span className="w-14 shrink-0 text-muted">{label}</span>
      <input type="range" className="min-w-0 flex-1" min={min} max={max} step={step} value={value}
        onChange={(e) => onLive(Number(e.target.value))} onPointerUp={onDone} onKeyUp={onDone} onBlur={onDone} />
      <span className="num w-9 text-right">{value}</span>
    </label>
  );
}

function ColorRow({ value, onChange, allowNone = false }: { value: string | null; onChange: (c: string | null) => void; allowNone?: boolean }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-wrap items-center gap-1">
      {allowNone ? <button type="button" onClick={() => onChange(null)} className={`h-5 rounded border px-1 text-[10px] ${value === null ? "ring-2 ring-accent" : "border-line"}`}>{t("ie.none")}</button> : null}
      {SWATCHES.map((c) => (
        <button key={c} type="button" aria-label={c} title={c} onClick={() => onChange(c)}
          className={`h-5 w-5 rounded border ${value?.toLowerCase() === c ? "ring-2 ring-accent" : "border-line"}`} style={{ background: c }} />
      ))}
      <input type="color" aria-label={t("ie.color")} value={value ?? "#000000"} className="h-5 w-8" onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

/** 밝기 히스토그램(로그 높이) + 레벨 검은 점 · 흰 점 표시. */
function Histogram({ data, black, white }: { data: Uint32Array; black: number; white: number }) {
  const max = Math.log1p(data.reduce((m, v) => Math.max(m, v), 0));
  const path = Array.from(data, (v, i) => `M${i + 0.5},64V${(64 - (Math.log1p(v) / (max || 1)) * 62).toFixed(1)}`).join("");
  return (
    <svg viewBox="0 0 256 64" className="h-16 w-full rounded border border-line bg-panel-2" preserveAspectRatio="none" aria-hidden>
      <path d={path} stroke="currentColor" className="text-muted" strokeWidth={1} />
      <line x1={black} x2={black} y1={0} y2={64} stroke="#4fb3ff" strokeWidth={1.5} />
      <line x1={white} x2={white} y1={0} y2={64} stroke="#f2a65a" strokeWidth={1.5} />
    </svg>
  );
}

/** 그림 파일 편집기: 왼쪽 도구 · 가운데 캔버스 · 오른쪽 제출처 · 레이어 · 보정 · 편집 기록 · 내보내기. */
export function ImageEditor({ docId }: { docId: number }) {
  const { t, tError } = useI18n();
  const [doc, setDoc] = useState<ImageDoc | null>(null);
  const [name, setName] = useState("");
  const history = useHistory<ImageEditSpec>(emptySpec());
  const spec = history.value;
  const [source, setSource] = useState<Pixels | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [zoom, setZoom] = useState(1);
  const [spaceHeld, setSpaceHeld] = useState(false);
  const [grabbing, setGrabbing] = useState(false);
  const [hover, setHover] = useState<Pt | null>(null);
  const [drawColor, setDrawColor] = useState("#000000");
  const [measured, setMeasured] = useState<Record<string, Box>>({});
  const [renaming, setRenaming] = useState<string | null>(null);
  const [padPx, setPadPx] = useState(40);
  const [padColor, setPadColor] = useState("#ffffff");
  const [cloneSource, setCloneSource] = useState<Box | null>(null);
  const [measure, setMeasure] = useState<{ px: number; length: string; unit: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  /** 잠깐 보이는 짧은 알림(아래 정보 막대, 캔버스를 밀지 않게). */
  const [flash, setFlash] = useState<string | null>(null);
  const [state, setState] = useState<"saved" | "saving" | "error">("saved");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const loaded = useRef(false);
  const fitted = useRef(false);
  const stageBox = useRef<HTMLDivElement>(null);
  const clipboard = useRef<Layer[]>([]);
  const pan = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const zoomAnchor = useRef<{ fx: number; fy: number; cx: number; cy: number } | null>(null);
  const catalog = useVenueCatalog();

  // 불러오기: 문서 → 원본 PNG → 프로젝트(제출처)
  useEffect(() => {
    void (async () => {
      try {
        const d = await imageDocs.get(docId);
        setDoc(d);
        setName(d.name);
        history.reset(normalize(d.spec));
        const [{ buffer, headers }, p] = await Promise.all([imageDocs.source(docId), projectApi.get(d.project_id)]);
        setWarnings((headers.get("X-Image-Warnings") ?? "").split(",").filter(Boolean));
        setSource(await decode(buffer));
        setProject(p);
        loaded.current = true;
      } catch (e) {
        setError(e);
      }
    })();
  }, [docId]); // eslint-disable-line react-hooks/exhaustive-deps

  // 자동 저장
  const save = useCallback(async () => {
    setState("saving");
    try {
      await imageDocs.save(docId, name.trim() || "Image", history.get());
      setState("saved");
    } catch (e) {
      setState("error");
      setError(e);
    }
  }, [docId, name, history]);
  useEffect(() => {
    if (!loaded.current) return;
    setState("saving");
    const timer = window.setTimeout(() => void save(), SAVE_MS);
    return () => window.clearTimeout(timer);
  }, [spec, name]); // eslint-disable-line react-hooks/exhaustive-deps

  // 픽셀: 편집 목록은 바뀔 때만, 전체 보정은 빠르게 다시
  const opsKey = JSON.stringify(spec.ops);
  const base = useMemo(() => {
    if (!source) return { pixels: null as Pixels | null, failed: null as OpOutside | null };
    try {
      return { pixels: applyOps(source, spec.ops), failed: null };
    } catch (e) {
      if (e instanceof OpOutside) return { pixels: null, failed: e };
      throw e;
    }
  }, [source, opsKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = useMemo(() => (base.pixels ? applyAdjust(base.pixels, spec.adjust) : null), [base, spec.adjust]);
  const hist = useMemo(() => (base.pixels ? histogram(base.pixels) : null), [base]);

  const venue = (project?.scene.publication ?? emptyPublication()).venue;
  const venueName = venue ? (catalog?.venues.find((v) => v.id === venue)?.name ?? venue) : null;
  /** 잠금: 제출처가 있고, 연구 사진 · 데이터 그래프일 때만(직접 그린 모식도는 손 편집 자유). */
  const locked = Boolean(venue) && LOCKED_CONTENT.includes(spec.content);
  const partialCount = spec.ops.filter(isPartial).length;
  const size = source ? sizeAfter(source.width, source.height, spec.ops) : { width: 1, height: 1 };
  const unit = Math.max(1, Math.min(size.width, size.height));
  const selected = spec.layers.filter((l) => selectedIds.includes(l.id));
  const single = selected.length === 1 ? selected[0] : null;
  const panning = spaceHeld || tool === "hand";

  const fit = useCallback(() => {
    const box = stageBox.current;
    if (!box || !shown) return;
    setZoom(clampZoom(Math.min(8, (box.clientWidth - 40) / shown.width, (box.clientHeight - 40) / shown.height)));
  }, [shown]);
  useEffect(() => {
    if (shown && !fitted.current) {
      fitted.current = true;
      fit();
    }
  }, [shown, fit]);

  /** Ctrl + 휠(노트북은 두 손가락 오므리기): 커서 자리를 기준으로 확대 · 축소. */
  useEffect(() => {
    const box = stageBox.current;
    if (!box) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const r = box.getBoundingClientRect();
      const cx = e.clientX - r.left;
      const cy = e.clientY - r.top;
      zoomAnchor.current = { fx: (box.scrollLeft + cx) / box.scrollWidth, fy: (box.scrollTop + cy) / box.scrollHeight, cx, cy };
      setZoom((z) => clampZoom(z * Math.exp(-e.deltaY * 0.0015)));
    };
    box.addEventListener("wheel", onWheel, { passive: false });
    return () => box.removeEventListener("wheel", onWheel);
  }, [source]);
  useLayoutEffect(() => {
    const box = stageBox.current;
    const a = zoomAnchor.current;
    if (!box || !a) return;
    box.scrollLeft = a.fx * box.scrollWidth - a.cx;
    box.scrollTop = a.fy * box.scrollHeight - a.cy;
    zoomAnchor.current = null;
  }, [zoom]);

  const setVenue = async (next: string | null) => {
    if (!project) return;
    try {
      const fresh = await projectApi.get(project.id);
      const publication = { ...(fresh.scene.publication ?? emptyPublication()), venue: next };
      await projectApi.saveScene(project.id, { ...fresh.scene, publication }, fresh.scene_revision);
      setProject(await projectApi.get(project.id));
      if (next && PARTIAL_TOOLS.includes(tool)) setTool("select");
    } catch (e) {
      setError(e);
    }
  };

  // 편집 도우미
  const commit = (patch: Partial<ImageEditSpec>) => history.commit({ ...history.get(), ...patch });
  const live = (patch: Partial<ImageEditSpec>) => history.live({ ...history.get(), ...patch });
  const setAdjust = (patch: Partial<ImageEditSpec["adjust"]>, final = false) => (final ? commit : live)({ adjust: { ...history.get().adjust, ...patch } });
  const addLayer = (layer: Layer) => {
    commit({ layers: [...history.get().layers, layer] });
    setSelectedIds([layer.id]);
    setTool("select");
  };
  /** 레이어 여러 개를 한 번에 바꾸기(id 로 찾아 바꿈). */
  const updateLayers = (changed: Layer[], final = true) => {
    const byId = new Map(changed.map((l) => [l.id, l]));
    const layers = history.get().layers.map((l) => byId.get(l.id) ?? l);
    if (final) commit({ layers });
    else live({ layers });
  };
  const updateLayer = (layer: Layer, final = true) => updateLayers([layer], final);
  const removeSelected = () => {
    if (!selectedIds.length) return;
    commit({ layers: history.get().layers.filter((l) => !selectedIds.includes(l.id)) });
    setSelectedIds([]);
  };
  const paste = (items: Layer[], offset: number) => {
    if (!items.length) return;
    const copies = items.map((l) => ({ ...shiftLayer(l, offset, offset), id: newId(l.kind), locked: false }) as Layer);
    commit({ layers: [...history.get().layers, ...copies] });
    setSelectedIds(copies.map((l) => l.id));
  };
  /** 그림 모양을 바꾸는 편집(자르기 · 회전 · 뒤집기 · 여백): 레이어도 같이 옮긴다. */
  const addGeometry = (op: EditOp) => {
    const s = history.get();
    commit({ ops: [...s.ops, op], layers: s.layers.map((l) => moveLayer(l, op, size.width, size.height)) });
  };
  const addPartial = (op: EditOp) => {
    if (locked) return setNotice(t("ie.lockedTool"));
    commit({ ops: [...history.get().ops, op] });
  };
  const base1 = { name: "", visible: true, locked: false, opacity: 1 };
  const strokeW = Math.max(2, Math.round(unit / 200));

  const onClick = (which: Tool, at: Pt) => {
    if (which === "text" || which === "label") {
      const label = which === "label";
      return addLayer({ ...base1, id: newId("text"), kind: "text", x: at.x, y: at.y, text: label ? nextPanelLetter(history.get().layers) : t("ie.newText"),
        size: Math.max(12, Math.round(unit / (label ? 10 : 18))), color: drawColor, bold: label, italic: false, font: "sans", background: null });
    }
    if (which === "scale_bar") {
      const cal = history.get().calibration;
      if (!cal) {
        setNotice(t("ie.needCalibration"));
        return setTool("measure");
      }
      return addLayer({ ...base1, id: newId("bar"), kind: "scale_bar", x: at.x, y: at.y, length: niceLength(size.width, cal),
        thickness: Math.max(3, Math.round(unit / 80)), color: "#ffffff", label_size: Math.max(10, Math.round(unit / 25)), show_label: true });
    }
    if (which === "eyedropper" && shown) {
      const x = Math.min(shown.width - 1, Math.max(0, Math.floor(at.x)));
      const y = Math.min(shown.height - 1, Math.max(0, Math.floor(at.y)));
      const i = (y * shown.width + x) * 4;
      const color = `#${hex2(shown.data[i])}${hex2(shown.data[i + 1])}${hex2(shown.data[i + 2])}`;
      setDrawColor(color);
      if (selected.length) updateLayers(selected.map((l) => ({ ...l, color }) as Layer));
      return setFlash(t("ie.picked", { color }));
    }
    if (which === "clone" && cloneSource) {
      addPartial({ kind: "clone", ...cloneSource, dx: at.x - cloneSource.w / 2, dy: at.y - cloneSource.h / 2 });
      setCloneSource(null);
    }
  };

  const onDrawn = (which: Tool, a: Pt, b: Pt) => {
    const r = dragBox(a, b);
    if (which === "line" || which === "arrow") {
      return addLayer({ ...base1, id: newId(which), kind: which, x1: a.x, y1: a.y, x2: b.x, y2: b.y, color: drawColor, width: strokeW,
        head: which === "arrow" ? strokeW * 5 : 0, dash: false, both: false });
    }
    if (which === "rect" || which === "ellipse") return addLayer({ ...base1, id: newId(which), kind: which, ...r, color: drawColor, width: strokeW, fill: null });
    if (which === "inset") {
      if (r.w < 2 || r.h < 2) return;
      // 고른 곳 오른쪽(모자라면 왼쪽)에 3배 크기로, 그림 폭의 40% 를 넘지 않게
      const w = Math.min(r.w * 3, size.width * 0.4);
      const h = (w * r.h) / r.w;
      const right = r.x + r.w + 20;
      const x = right + w <= size.width ? right : Math.max(0, r.x - 20 - w);
      const y = Math.max(0, Math.min(r.y, size.height - h));
      return addLayer({ ...base1, id: newId("inset"), kind: "inset", sx: r.x, sy: r.y, sw: r.w, sh: r.h, x, y, w, color: "#ffffff", width: strokeW, show_source: true });
    }
    if (which === "crop") {
      addGeometry({ kind: "crop", ...r });
      return setTool("select");
    }
    if (which === "measure") return setMeasure({ px: Math.hypot(b.x - a.x, b.y - a.y), length: "", unit: history.get().calibration?.unit ?? "µm" });
    if (which === "region_adjust") return addPartial({ kind: "region_adjust", ...r, brightness: 20, contrast: 0 });
    if (which === "erase") return addPartial({ kind: "erase", ...r, color: "#ffffff" });
    if (which === "clone") return setCloneSource(r);
  };

  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(() => setFlash(null), 3000);
    return () => window.clearTimeout(timer);
  }, [flash]);

  // 단축키(매번 최신 값으로 다시 붙임)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      const mod = e.ctrlKey || e.metaKey;
      const k = e.key.toLowerCase();
      if (e.key === " ") {
        e.preventDefault();
        return setSpaceHeld(true);
      }
      if (mod && k === "z") {
        e.preventDefault();
        return e.shiftKey ? history.redo() : history.undo();
      }
      if (mod && k === "y") { e.preventDefault(); return history.redo(); }
      if (mod && k === "0") { e.preventDefault(); return fit(); }
      if (mod && k === "1") { e.preventDefault(); return setZoom(1); }
      if (mod && (k === "=" || k === "+")) { e.preventDefault(); return setZoom((z) => clampZoom(z * 1.25)); }
      if (mod && k === "-") { e.preventDefault(); return setZoom((z) => clampZoom(z / 1.25)); }
      if (mod && k === "a") { e.preventDefault(); return setSelectedIds(spec.layers.filter((l) => !l.locked).map((l) => l.id)); }
      if (mod && k === "c") { clipboard.current = selected; return; }
      if (mod && k === "v") { e.preventDefault(); return paste(clipboard.current, 20); }
      if (mod && k === "d") { e.preventDefault(); return paste(selected, 20); }
      if ((e.key === "Delete" || e.key === "Backspace") && selectedIds.length) return removeSelected();
      if (e.key.startsWith("Arrow") && selected.length) {
        e.preventDefault();
        const step = e.shiftKey ? 10 : 1;
        const dx = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
        const dy = e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0;
        return updateLayers(selected.map((l) => shiftLayer(l, dx, dy)));
      }
      if (e.key === "Escape") {
        setCloneSource(null);
        setMeasure(null);
        setSelectedIds([]);
        return setTool("select");
      }
      const next = KEYS[k];
      if (next && !mod && !(PARTIAL_TOOLS.includes(next) && locked)) setTool(next);
    };
    const onUp = (e: KeyboardEvent) => {
      if (e.key === " ") setSpaceHeld(false);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onUp);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onUp);
    };
  });

  const download = async (format: "png" | "tiff" | "svg" | "pdf" | "json") => {
    setBusy(format);
    setError(null);
    try {
      await save();
      const { buffer } = await binary(`/image-docs/${docId}/export?format=${format}`);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([buffer]));
      a.download = `${name.trim() || "image"}${format === "json" ? "_edit_record.json" : `.${format}`}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  // 화면 옮기기(스페이스 + 끌기, 손 도구)
  const onPanDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!panning || !stageBox.current) return;
    pan.current = { x: e.clientX, y: e.clientY, left: stageBox.current.scrollLeft, top: stageBox.current.scrollTop };
    setGrabbing(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPanMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const p = pan.current;
    if (!p || !stageBox.current) return;
    stageBox.current.scrollLeft = p.left - (e.clientX - p.x);
    stageBox.current.scrollTop = p.top - (e.clientY - p.y);
  };
  const onPanUp = () => {
    pan.current = null;
    setGrabbing(false);
  };

  if (!doc || !source) return <div className="p-4 text-muted">{error ? tError(error) : t("common.loading")}</div>;
  const toolButton = (k: Tool) => {
    const off = PARTIAL_TOOLS.includes(k) && locked;
    return (
      <button key={k} type="button" disabled={off} title={`${t(`ie.tool.${k}` as MessageKey)}${SHORTCUT[k] ? ` (${SHORTCUT[k]})` : ""} — ${off ? t("ie.lockedTool") : t(`ie.toolHelp.${k}` as MessageKey)}`}
        onClick={() => { setTool(k); setCloneSource(null); setNotice(null); }}
        className={`relative flex flex-col items-center gap-0.5 rounded border px-1 py-1.5 text-[10.5px] leading-tight disabled:cursor-not-allowed disabled:opacity-35 ${tool === k ? "border-accent bg-accent/15 text-ink" : "border-line/60 text-muted hover:border-muted hover:text-ink"}`}>
        <ToolIcon tool={k} />
        <span className="text-center">{t(`ie.tool.${k}` as MessageKey)}</span>
        {SHORTCUT[k] ? <span className="absolute right-0.5 top-0.5 text-[9px] text-muted">{SHORTCUT[k]}</span> : null}
        {off ? <span className="absolute left-0.5 top-0.5 text-[9px]">🔒</span> : null}
      </button>
    );
  };
  const hint = cloneSource ? t("ie.cloneHint") : t(`ie.toolHelp.${tool}` as MessageKey);
  const layerName = (l: Layer, i: number) => l.name || (l.kind === "text" ? l.text.split("\n")[0].slice(0, 24) : `${t(`ie.kind.${l.kind}` as MessageKey)} ${i + 1}`);
  const pickLayer = (id: string, additive: boolean) => {
    setTool("select");
    setSelectedIds((ids) => (additive ? (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]) : [id]));
  };
  // 정보 막대: 커서 자리 · 실제 길이 · 픽셀 값
  const info = (() => {
    if (!hover || !shown) return null;
    const x = Math.floor(hover.x);
    const y = Math.floor(hover.y);
    if (x < 0 || y < 0 || x >= shown.width || y >= shown.height) return null;
    const i = (y * shown.width + x) * 4;
    const cal = spec.calibration;
    const real = cal ? ` (${Number((hover.x * cal.pixel_size).toPrecision(4))}, ${Number((hover.y * cal.pixel_size).toPrecision(4))} ${cal.unit})` : "";
    return `x ${x}, y ${y} px${real} · RGB ${shown.data[i]}, ${shown.data[i + 1]}, ${shown.data[i + 2]}`;
  })();

  return (
    <div className="grid h-[calc(100vh-40px)] min-h-[600px] grid-cols-[176px_minmax(0,1fr)_300px] grid-rows-[auto_minmax(0,1fr)]">
      {/* 위 막대 */}
      <header className="col-span-3 flex flex-wrap items-center gap-2 border-b border-line bg-panel px-3 py-1.5 text-[12px]">
        <Link href="/figure" className="text-[11px] text-accent hover:underline">← {t("nav.figure")}</Link>
        <div className="w-56"><TextInput value={name} maxLength={120} onChange={(e) => setName(e.target.value)} aria-label={t("common.name")} /></div>
        <Button disabled={!history.canUndo} onClick={history.undo} title="Ctrl+Z">{t("ie.undo")}</Button>
        <Button disabled={!history.canRedo} onClick={history.redo} title="Ctrl+Y">{t("ie.redo")}</Button>
        <span className="num text-muted">{size.width} × {size.height} px</span>
        <div className="flex items-center gap-1">
          <Button onClick={() => setZoom((z) => clampZoom(z / 1.25))} title="Ctrl+-">−</Button>
          <span className="num w-12 text-center">{Math.round(zoom * 100)}%</span>
          <Button onClick={() => setZoom((z) => clampZoom(z * 1.25))} title="Ctrl++">+</Button>
          <Button variant="ghost" onClick={fit} title="Ctrl+0">{t("ie.fit")}</Button>
          <Button variant="ghost" onClick={() => setZoom(1)} title="Ctrl+1">100%</Button>
        </div>
        <span className="ml-auto text-muted">{state === "saving" ? t("ie.saving") : state === "error" ? t("ie.saveFailed") : t("ie.saved")}</span>
      </header>

      {/* 왼쪽 도구 */}
      <aside className="flex flex-col gap-1 overflow-auto border-r border-line p-2">
        <label className="flex items-center gap-1 px-1 text-[10px] text-muted">
          {t("ie.drawColor")}
          <input type="color" value={drawColor} onChange={(e) => setDrawColor(e.target.value)} className="ml-auto h-5 w-8" />
        </label>
        <div className="mt-1 px-1 text-[10px] font-semibold text-muted">{t("ie.groupDraw")} <span className="font-normal">· {t("ie.groupDrawNote")}</span></div>
        <div className="grid grid-cols-2 gap-1">{SHAPE_TOOLS.map(toolButton)}</div>
        <div className="mt-2 px-1 text-[10px] font-semibold text-muted">{t("ie.groupImage")} <span className="font-normal">· {t("ie.groupImageNote")}</span></div>
        <div className="grid grid-cols-2 gap-1">{IMAGE_TOOLS.map(toolButton)}</div>
        <div className="mt-2 px-1 text-[10px] font-semibold text-muted">{t("ie.groupPartial")} <span className="font-normal">· {locked ? t("ie.groupPartialLocked") : t("ie.groupPartialNote")}</span></div>
        <div className="grid grid-cols-2 gap-1">{PARTIAL_TOOLS.map(toolButton)}</div>
        <p className="mt-2 px-1 text-[10px] text-muted">{t("ie.shortcuts")}</p>
      </aside>

      {/* 가운데 캔버스 */}
      <main className="flex min-h-0 flex-col">
        <div className="border-b border-line px-3 py-1 text-[11px] text-muted">{hint}</div>
        {notice ? <Notice tone="warning">{notice}</Notice> : null}
        {base.failed ? <Notice tone="error">{t("error.image_op_outside", { index: base.failed.index + 1, kind: base.failed.kind })}</Notice> : null}
        {locked && partialCount ? <Notice tone="error">{t("ie.lockedExisting", { count: partialCount, venue: venueName ?? "" })}</Notice> : null}
        <div ref={stageBox} onPointerDown={onPanDown} onPointerMove={onPanMove} onPointerUp={onPanUp} onPointerCancel={onPanUp}
          className="min-h-0 flex-1 overflow-auto bg-[repeating-conic-gradient(#2a2f36_0%_25%,#22262c_0%_50%)] bg-[length:16px_16px]"
          style={{ cursor: panning ? (grabbing ? "grabbing" : "grab") : undefined }}>
          {shown ? (
            <div className="w-fit p-5">
              <div className="shadow-lg">
                <Stage image={shown} zoom={zoom} layers={spec.layers} calibration={spec.calibration} selectedIds={selectedIds} tool={tool} panning={panning}
                  cloneSource={cloneSource} measured={measured} onMeasure={(id, b) => setMeasured((m) => ({ ...m, [id]: b }))}
                  onSelect={setSelectedIds} onLayers={(changed, final) => (final ? history.settle() : updateLayers(changed, false))}
                  onDrawn={onDrawn} onClick={onClick} onHover={setHover} />
              </div>
            </div>
          ) : null}
        </div>
        <div className="num flex h-6 shrink-0 items-center gap-3 border-t border-line px-3 text-[11px] text-muted">
          <span>{info ?? t("ie.infoIdle")}</span>
          {flash ? <span className="text-ink">{flash}</span> : null}
          <span className="ml-auto">{t("ie.selectedCount", { count: selectedIds.length })}</span>
        </div>
      </main>

      {/* 오른쪽 칸 */}
      <aside className="min-h-0 overflow-auto border-l border-line text-[12px]">
        <Section title={t("ie.venue")} right={venue ? <Badge tone="warn">{t("ie.lockedBadge")}</Badge> : <Badge tone="ok">{t("ie.freeBadge")}</Badge>}>
          <Select value={venue ?? ""} onChange={(e) => void setVenue(e.target.value || null)}>
            <option value="">{t("ie.noVenue")}</option>
            {(catalog?.venues ?? []).map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </Select>
          <span className="text-[11px] text-muted">{t("ie.content")}</span>
          <Select value={spec.content} onChange={(e) => commit({ content: e.target.value as ImageEditSpec["content"] })}>
            {CONTENT_KINDS.map((c) => <option key={c} value={c}>{t(`ie.content.${c}` as MessageKey)}</option>)}
          </Select>
          <p className="text-[11px] text-muted">{venue ? t(`ie.rules.${spec.content}` as MessageKey) : t("ie.venueFreeHelp")}</p>
        </Section>

        {measure ? (
          <Section title={t("ie.measureTitle")}>
            <p className="text-[11px] text-muted">{t("ie.measureHelp", { px: measure.px.toFixed(1) })}</p>
            <div className="flex items-center gap-1">
              <TextInput type="number" min={0} step="any" autoFocus value={measure.length} placeholder={t("ie.realLength")} onChange={(e) => setMeasure({ ...measure, length: e.target.value })} />
              <Select value={measure.unit} onChange={(e) => setMeasure({ ...measure, unit: e.target.value })}>{UNITS.map((u) => <option key={u}>{u}</option>)}</Select>
            </div>
            <div className="flex gap-1">
              <Button variant="primary" disabled={!(Number(measure.length) > 0)} onClick={() => {
                commit({ calibration: { pixel_size: Number(measure.length) / measure.px, unit: measure.unit } });
                setMeasure(null);
                setNotice(null);
                setTool("scale_bar");
              }}>{t("ie.setScale")}</Button>
              <Button variant="ghost" onClick={() => setMeasure(null)}>{t("common.cancel")}</Button>
            </div>
          </Section>
        ) : null}

        {selected.length ? (
          <Section title={single ? t("ie.selected") : t("ie.selectedMany", { count: selected.length })}
            right={<button type="button" className="text-[11px] text-err hover:underline" onClick={removeSelected}>{t("common.delete")}</button>}>
            <div className="flex flex-wrap items-center gap-1">
              {ALIGNS.map((a) => (
                <Button key={a.how} title={t(`ie.align.${a.how}` as MessageKey)}
                  onClick={() => commit({ layers: alignLayers(spec.layers, selectedIds, a.how, size.width, size.height, spec.calibration, measured) })}>{a.icon}</Button>
              ))}
            </div>
            <p className="text-[10px] text-muted">{selected.length > 1 ? t("ie.alignToSelection") : t("ie.alignToImage")}</p>
            <div className="flex gap-1">
              <Button onClick={() => paste(selected, 20)} title="Ctrl+D">{t("ie.duplicate")}</Button>
            </div>
            {single?.kind === "text" ? (
              <>
                <textarea className="min-h-[48px] rounded border border-line bg-panel-2 p-1 text-[12px]" value={single.text} maxLength={500}
                  onChange={(e) => e.target.value && updateLayer({ ...single, text: e.target.value }, false)} onBlur={history.settle} />
                <div className="flex flex-wrap gap-0.5" title={t("ie.insertSymbol")}>
                  {SYMBOLS.map((c) => (
                    <button key={c} type="button" className="h-5 min-w-5 rounded border border-line px-0.5 text-[11px] hover:border-accent"
                      onClick={() => updateLayer({ ...single, text: single.text + c })}>{c}</button>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Select value={single.font} onChange={(e) => updateLayer({ ...single, font: e.target.value as FontKey })}>
                    {(["sans", "arial", "serif"] as const).map((f) => <option key={f} value={f}>{t(`ie.font.${f}` as MessageKey)}</option>)}
                  </Select>
                  <Toggle label={t("ie.bold")} checked={single.bold} onChange={(v) => updateLayer({ ...single, bold: v })} />
                  <Toggle label={t("ie.italic")} checked={single.italic} onChange={(v) => updateLayer({ ...single, italic: v })} />
                </div>
                <Slider label={t("ie.size")} value={Math.round(single.size)} min={4} max={Math.max(200, Math.round(unit / 3))} onLive={(v) => updateLayer({ ...single, size: v }, false)} onDone={history.settle} />
                <span className="text-[11px] text-muted">{t("ie.textBackground")}</span>
                <ColorRow allowNone value={single.background} onChange={(c) => updateLayer({ ...single, background: c })} />
              </>
            ) : null}
            {single?.kind === "line" || single?.kind === "arrow" ? (
              <>
                <Slider label={t("ie.width")} value={Math.round(single.width)} min={1} max={Math.max(40, Math.round(unit / 20))} onLive={(v) => updateLayer({ ...single, width: v }, false)} onDone={history.settle} />
                {single.kind === "arrow" ? <Slider label={t("ie.head")} value={Math.round(single.head)} min={0} max={Math.max(120, Math.round(unit / 5))} onLive={(v) => updateLayer({ ...single, head: v }, false)} onDone={history.settle} /> : null}
                <div className="flex flex-wrap gap-2">
                  <Toggle label={t("ie.dash")} checked={single.dash} onChange={(v) => updateLayer({ ...single, dash: v })} />
                  {single.kind === "arrow" ? <Toggle label={t("ie.both")} checked={single.both} onChange={(v) => updateLayer({ ...single, both: v })} /> : null}
                </div>
              </>
            ) : null}
            {single?.kind === "rect" || single?.kind === "ellipse" ? (
              <>
                <Slider label={t("ie.width")} value={Math.round(single.width)} min={0} max={Math.max(40, Math.round(unit / 20))} onLive={(v) => updateLayer({ ...single, width: v }, false)} onDone={history.settle} />
                <span className="text-[11px] text-muted">{t("ie.fill")}</span>
                <ColorRow allowNone value={single.fill} onChange={(c) => updateLayer({ ...single, fill: c })} />
              </>
            ) : null}
            {single?.kind === "inset" ? (
              <>
                <Slider label={t("ie.width")} value={Math.round(single.width)} min={0} max={Math.max(40, Math.round(unit / 20))} onLive={(v) => updateLayer({ ...single, width: v }, false)} onDone={history.settle} />
                <Toggle label={t("ie.showSource")} checked={single.show_source} onChange={(v) => updateLayer({ ...single, show_source: v })} />
                <p className="num text-[11px] text-muted">{t("ie.insetZoom", { zoom: (single.w / single.sw).toFixed(1) })}</p>
              </>
            ) : null}
            {single?.kind === "scale_bar" ? (
              <>
                <label className="flex items-center gap-1 text-[11px]"><span className="w-14 text-muted">{t("ie.length")}</span>
                  <TextInput type="number" min={0} step="any" defaultValue={single.length} key={single.id + single.length}
                    onBlur={(e) => Number(e.target.value) > 0 && updateLayer({ ...single, length: Number(e.target.value) })} />
                  <span>{spec.calibration?.unit}</span>
                </label>
                <Slider label={t("ie.thickness")} value={Math.round(single.thickness)} min={1} max={Math.max(60, Math.round(unit / 10))} onLive={(v) => updateLayer({ ...single, thickness: v }, false)} onDone={history.settle} />
                <Slider label={t("ie.size")} value={Math.round(single.label_size)} min={4} max={Math.max(200, Math.round(unit / 3))} onLive={(v) => updateLayer({ ...single, label_size: v }, false)} onDone={history.settle} />
                <Toggle label={t("ie.showLabel")} checked={single.show_label} onChange={(v) => updateLayer({ ...single, show_label: v })} />
              </>
            ) : null}
            <span className="text-[11px] text-muted">{t("ie.color")}</span>
            <ColorRow value={single ? single.color : null} onChange={(c) => c && updateLayers(selected.map((l) => ({ ...l, color: c }) as Layer))} />
            <Slider label={t("ie.opacity")} value={Math.round(selected[0].opacity * 100)} min={0} max={100}
              onLive={(v) => updateLayers(selected.map((l) => ({ ...l, opacity: v / 100 }) as Layer), false)} onDone={history.settle} />
          </Section>
        ) : null}

        <Section title={t("ie.layers")}>
          {spec.layers.length === 0 ? <p className="text-[11px] text-muted">{t("ie.noLayers")}</p> : <p className="text-[10px] text-muted">{t("ie.layersHelp")}</p>}
          {[...spec.layers].reverse().map((l) => {
            const i = spec.layers.indexOf(l);
            const swap = (j: number) => {
              const layers = [...spec.layers];
              [layers[i], layers[j]] = [layers[j], layers[i]];
              commit({ layers });
            };
            return (
              <div key={l.id} className={`flex items-center gap-1 rounded px-1 py-0.5 ${selectedIds.includes(l.id) ? "bg-accent/15" : "hover:bg-panel-2"}`}>
                <input type="checkbox" aria-label={t("ie.visible")} title={t("ie.visible")} checked={l.visible} onChange={(e) => updateLayer({ ...l, visible: e.target.checked })} />
                <button type="button" aria-label={t("ie.lockLayer")} title={t("ie.lockLayer")} className={`w-4 text-[11px] ${l.locked ? "" : "opacity-25 hover:opacity-80"}`}
                  onClick={() => {
                    updateLayer({ ...l, locked: !l.locked });
                    if (!l.locked) setSelectedIds((ids) => ids.filter((x) => x !== l.id));
                  }}>🔒</button>
                {renaming === l.id ? (
                  <input autoFocus aria-label={t("common.name")} className="min-w-0 flex-1 rounded border border-line bg-panel-2 px-1 text-[12px]" defaultValue={l.name} maxLength={60}
                    onBlur={(e) => { if (e.target.value !== l.name) updateLayer({ ...l, name: e.target.value }); setRenaming(null); }}
                    onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") setRenaming(null); }} />
                ) : (
                  <button type="button" className={`min-w-0 flex-1 truncate text-left ${l.locked ? "text-muted" : ""}`} title={t("ie.renameHint")}
                    onClick={(e) => !l.locked && pickLayer(l.id, e.shiftKey)} onDoubleClick={() => setRenaming(l.id)}>{layerName(l, i)}</button>
                )}
                <button type="button" aria-label={t("ie.up")} disabled={i === spec.layers.length - 1} className="text-muted disabled:opacity-30" onClick={() => swap(i + 1)}>▲</button>
                <button type="button" aria-label={t("ie.down")} disabled={i === 0} className="text-muted disabled:opacity-30" onClick={() => swap(i - 1)}>▼</button>
              </div>
            );
          })}
        </Section>

        <Section title={t("ie.adjust")} right={<button type="button" className="text-[11px] text-muted hover:underline" onClick={() => commit({ adjust: { ...NEUTRAL } })}>{t("ie.reset")}</button>}>
          {hist ? <Histogram data={hist} black={spec.adjust.black} white={spec.adjust.white} /> : null}
          <Slider label={t("ie.black")} value={spec.adjust.black} min={0} max={254} onLive={(v) => setAdjust({ black: Math.min(v, spec.adjust.white - 1) })} onDone={history.settle} />
          <Slider label={t("ie.white")} value={spec.adjust.white} min={1} max={255} onLive={(v) => setAdjust({ white: Math.max(v, spec.adjust.black + 1) })} onDone={history.settle} />
          <div><Button onClick={() => base.pixels && setAdjust(autoLevels(base.pixels), true)} title={t("ie.autoLevelsHelp")}>{t("ie.autoLevels")}</Button></div>
          <Slider label={t("ie.brightness")} value={spec.adjust.brightness} min={-100} max={100} onLive={(v) => setAdjust({ brightness: v })} onDone={history.settle} />
          <Slider label={t("ie.contrast")} value={spec.adjust.contrast} min={-100} max={100} onLive={(v) => setAdjust({ contrast: v })} onDone={history.settle} />
          <Slider label={t("ie.gamma")} value={spec.adjust.gamma} min={0.2} max={5} step={0.05} onLive={(v) => setAdjust({ gamma: v })} onDone={history.settle} />
          <Slider label={t("ie.saturation")} value={spec.adjust.saturation} min={-100} max={100} onLive={(v) => setAdjust({ saturation: v })} onDone={history.settle} />
          <div className="flex flex-wrap gap-2">
            <Toggle label={t("ie.grayscale")} checked={spec.adjust.grayscale} onChange={(v) => setAdjust({ grayscale: v }, true)} />
            <Toggle label={t("ie.invert")} checked={spec.adjust.invert} onChange={(v) => setAdjust({ invert: v }, true)} />
          </div>
          <label className="flex items-center gap-1 text-[11px]"><span className="w-14 shrink-0 text-muted">{t("ie.tint")}</span>
            <Select value={spec.adjust.tint} onChange={(e) => setAdjust({ tint: e.target.value as Tint }, true)}>
              <option value="none">{t("ie.none")}</option>
              {(Object.keys(TINTS) as (keyof typeof TINTS)[]).map((k) => <option key={k} value={k}>{t(`ie.tint.${k}` as MessageKey)}</option>)}
            </Select>
          </label>
          <div className="flex flex-wrap gap-1">
            <Button onClick={() => addGeometry({ kind: "rotate", turns: 3 })}>{t("ie.rotateLeft")}</Button>
            <Button onClick={() => addGeometry({ kind: "rotate", turns: 1 })}>{t("ie.rotateRight")}</Button>
            <Button onClick={() => addGeometry({ kind: "flip", axis: "h" })}>{t("ie.flipH")}</Button>
            <Button onClick={() => addGeometry({ kind: "flip", axis: "v" })}>{t("ie.flipV")}</Button>
          </div>
          <div className="flex items-center gap-1 text-[11px]">
            <span className="shrink-0 text-muted">{t("ie.pad")}</span>
            <div className="w-16"><TextInput type="number" min={1} max={20000} value={padPx} onChange={(e) => setPadPx(Math.max(1, Math.min(20000, Math.round(Number(e.target.value) || 1))))} /></div>
            <span>px</span>
            <input type="color" aria-label={t("ie.color")} value={padColor} onChange={(e) => setPadColor(e.target.value)} className="h-5 w-8" />
            <Button onClick={() => addGeometry({ kind: "pad", top: padPx, right: padPx, bottom: padPx, left: padPx, color: padColor })}>{t("ie.addPad")}</Button>
          </div>
          <p className="text-[11px] text-muted">{t("ie.adjustNote")}</p>
        </Section>

        <Section title={t("ie.scale")}>
          {spec.calibration ? (
            <div className="flex items-center gap-1 text-[11px]">
              <span className="num">{t("ie.scaleIs", { value: Number(spec.calibration.pixel_size.toPrecision(4)), unit: spec.calibration.unit })}</span>
              <button type="button" className="ml-auto text-muted hover:underline" onClick={() => commit({ calibration: null })}>{t("common.delete")}</button>
            </div>
          ) : <p className="text-[11px] text-muted">{t("ie.noScale")}</p>}
          <Button onClick={() => setTool("measure")}>{t("ie.tool.measure")}</Button>
        </Section>

        <Section title={t("ie.ops")}>
          {spec.ops.length === 0 ? <p className="text-[11px] text-muted">{t("ie.noOps")}</p> : null}
          {spec.ops.map((op, i) => (
            <div key={i} className="flex flex-col gap-1 rounded border border-line p-1">
              <div className="flex items-center gap-1">
                <span className="num text-muted">{i + 1}.</span>
                <span>{t(`ie.op.${op.kind}` as MessageKey)}</span>
                {isPartial(op) ? <Badge tone={locked ? "err" : "warn"}>{t("ie.partialBadge")}</Badge> : null}
                <button type="button" className="ml-auto text-[11px] text-muted hover:text-err" onClick={() => commit({ ops: spec.ops.filter((_, k) => k !== i) })}>{t("common.delete")}</button>
              </div>
              {op.kind === "region_adjust" ? (
                <>
                  <Slider label={t("ie.brightness")} value={op.brightness} min={-100} max={100} onLive={(v) => live({ ops: spec.ops.map((o, k) => (k === i ? { ...op, brightness: v } : o)) })} onDone={history.settle} />
                  <Slider label={t("ie.contrast")} value={op.contrast} min={-100} max={100} onLive={(v) => live({ ops: spec.ops.map((o, k) => (k === i ? { ...op, contrast: v } : o)) })} onDone={history.settle} />
                </>
              ) : null}
              {op.kind === "erase" ? <ColorRow value={op.color} onChange={(c) => c && commit({ ops: spec.ops.map((o, k) => (k === i ? { ...op, color: c } : o)) })} /> : null}
            </div>
          ))}
          {spec.ops.some((o) => o.kind === "crop" || o.kind === "pad" || o.kind === "rotate" || o.kind === "flip") ? <p className="text-[11px] text-muted">{t("ie.opsNote")}</p> : null}
        </Section>

        <Section title={t("ie.export")}>
          <div className="flex flex-wrap gap-1">
            {(["png", "tiff", "svg", "pdf"] as const).map((f) => (
              <Button key={f} disabled={busy !== null || (locked && partialCount > 0)} onClick={() => void download(f)}>{busy === f ? t("common.loading") : f.toUpperCase()}</Button>
            ))}
            <Button disabled={busy !== null} onClick={() => void download("json")}>{busy === "json" ? t("common.loading") : t("ie.record")}</Button>
          </div>
          <label className="flex items-center gap-1 text-[11px]"><span className="text-muted">DPI</span>
            <TextInput type="number" min={72} max={1200} defaultValue={spec.dpi} key={spec.dpi}
              onBlur={(e) => { const v = Math.round(Number(e.target.value)); if (v >= 72 && v <= 1200 && v !== spec.dpi) commit({ dpi: v }); }} />
            <span className="num text-muted">{t("ie.printSize", { w: ((size.width / spec.dpi) * 25.4).toFixed(1), h: ((size.height / spec.dpi) * 25.4).toFixed(1) })}</span>
          </label>
          <p className="text-[11px] text-muted">{t("ie.exportNote")}</p>
          {warnings.map((w) => <Notice key={w} tone="warning">{t(`ie.warn.${w}` as MessageKey)}</Notice>)}
          {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        </Section>
      </aside>
    </div>
  );
}
