"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { Button, Select, TextInput } from "@/components/ui";
import { EditByWords } from "@/features/costs/EditByWords";
import { TextToDoc } from "@/features/costs/TextToDoc";
import { useVenueCatalog } from "@/features/editor/publication/publication";
import { emptyPublication } from "@/features/editor/state/defaults";
import { useI18n } from "@/i18n/I18nProvider";
import { binary } from "@/lib/api/client";
import { imageDocs, projects as projectApi } from "@/lib/api/endpoints";
import type { Project } from "@/lib/api/types";
import { alignLayers, layerBox, moveLayer, movePoint, newId, nextPanelLetter, niceLength, shiftLayer, unionBox, type Box } from "./geometry";
import { LayerProject } from "./LayerShape";
import { OptionsBar } from "./OptionsBar";
import { isShaded, reshade } from "./shade";
import { CompareBar, ImportNotice, OriginalOverlay } from "./OriginView";
import { reorder } from "./pick";
import { EmptyPage, isBlankPage } from "./EmptyPage";
import { layersOf, moveScene, sceneBox, sceneName, withBoxes } from "./scenes";
import { AdjustPanel } from "./panels/AdjustPanel";
import { DesignPanel } from "./panels/DesignPanel";
import { LinksPanel } from "./panels/LinksPanel";
import { findLinks, followLinks, keepCentered, linkPair, linkStatus, makeLink, snapDependent, targetAt, type LinkStatus } from "./links";
import { ScenesPanel } from "./panels/ScenesPanel";
import { ExportPanel, type ExportFormat } from "./panels/ExportPanel";
import { HistoryPanel } from "./panels/HistoryPanel";
import { LayersPanel } from "./panels/LayersPanel";
import { adjustLayers, applyAdjust, applyOps, autoLevels, histogram, isBlank, OpOutside, sizeAfter, type Pixels } from "./pixels";
import { deleteNode, formatPath, parsePath, penD, shapeD } from "./pathData";
import { dragBox, Stage, type NodeEdit, type Pt, type Tool } from "./Stage";
import { toPath, transformLayer, type Change } from "./transform";
import { defaultStyle, withStyle, type Style, type StyleKey } from "./style";
import { KEYS, PARTIAL_TOOLS, Toolbar } from "./Toolbar";
import { emptySpec, isPartial, LOCKED_CONTENT, NEUTRAL, type EditOp, type ImageDoc, type ImageEditSpec, type Layer, type Link as LayerLink } from "./types";
import { loadFonts } from "./textSize";
import { useHistory } from "./useHistory";
import { makePages, paperToned } from "./pages";
import { SetBar } from "./SetBar";

const SAVE_MS = 600;
const UNITS = ["nm", "µm", "mm", "Å", "m"];
const MIN_ZOOM = 0.02;
const MAX_ZOOM = 16;
const clampZoom = (z: number) => Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z));
type Tab = "scenes" | "design" | "links" | "adjust" | "history" | "export" | "draw";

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
  const full = { ...emptySpec(), ...spec, adjust: { ...NEUTRAL, ...spec.adjust }, layers, links: spec.links ?? [] };
  return { ...full, scenes: withBoxes(full, full.calibration) };
}

const hex2 = (n: number) => n.toString(16).padStart(2, "0");

/** 그림 파일 편집기(포토샵 짜임): 위 막대 · 옵션 막대 / 왼쪽 도구 막대 · 가운데 캔버스(+ 말로 고치기) · 오른쪽 탭 + 레이어. */
export function ImageEditor({ docId }: { docId: number }) {
  const { t, tError } = useI18n();
  const [doc, setDoc] = useState<ImageDoc | null>(null);
  const [name, setName] = useState("");
  const history = useHistory<ImageEditSpec>(emptySpec());
  const spec = history.value;
  const [preview, setPreview] = useState<ImageEditSpec | null>(null);
  const view = preview ?? spec;
  const [source, setSource] = useState<Pixels | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [nodeEdit, setNodeEdit] = useState<NodeEdit | null>(null);
  const [style, setStyle] = useState<Style>(defaultStyle(1000));
  const [tab, setTab] = useState<Tab>("adjust");
  useEffect(() => {
    // 빈 캔버스(모식도)로 만들었으면 '글 → 모식도' 탭부터
    if (new URLSearchParams(window.location.search).get("schematic")) setTab("draw");
  }, []);
  /** 열어 둔 장면(이 장면의 요소만 보이고 고쳐진다). */
  const [focus, setFocus] = useState<string | null>(null);
  const center = useRef<Box | null>(null);
  const page = useRef<HTMLDivElement>(null);
  const router = useRouter();
  /** 장면마다 그림을 따로 만드는 중이면 몇 장째인지. */
  const [paging, setPaging] = useState<{ done: number; all: number } | null>(null);
  const [pageRound, setPageRound] = useState(0);
  const [drawAnyway, setDrawAnyway] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [spaceHeld, setSpaceHeld] = useState(false);
  const [grabbing, setGrabbing] = useState(false);
  const [hover, setHover] = useState<Pt | null>(null);
  const [cloneSource, setCloneSource] = useState<Box | null>(null);
  const [measure, setMeasure] = useState<{ px: number; length: string; unit: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [help, setHelp] = useState(false);
  /** 원본과 비교: 왼쪽에서 몇 % 까지 원본을 보일지(null 이면 끔). */
  const [compare, setCompare] = useState<number | null>(null);
  const [state, setState] = useState<"saved" | "saving" | "error">("saved");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<ExportFormat | null>(null);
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
        const [d] = await Promise.all([imageDocs.get(docId), loadFonts()]);
        setDoc(d);
        setName(d.name);
        history.reset(normalize(d.spec));
        // 장면이 있는 그림은 '장면' 탭부터, 모양만 있는 그림(논문에서 가져온 그림 등)은 '디자인 고르기' 탭부터
        if (d.spec.scenes?.length) setTab("scenes");
        else if (d.spec.layers.length && !new URLSearchParams(window.location.search).get("schematic")) setTab("design");
        const [{ buffer, headers }, p] = await Promise.all([imageDocs.source(docId), projectApi.get(d.project_id)]);
        setWarnings((headers.get("X-Image-Warnings") ?? "").split(",").filter(Boolean));
        const pixels = await decode(buffer);
        setStyle(defaultStyle(Math.min(pixels.width, pixels.height)));
        setSource(pixels);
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
  const opsKey = JSON.stringify(view.ops);
  const base = useMemo(() => {
    if (!source) return { pixels: null as Pixels | null, failed: null as OpOutside | null };
    try {
      return { pixels: applyOps(source, view.ops), failed: null };
    } catch (e) {
      if (e instanceof OpOutside) return { pixels: null, failed: e };
      throw e;
    }
  }, [source, opsKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = useMemo(() => (base.pixels ? applyAdjust(base.pixels, view.adjust) : null), [base, view.adjust]);
  const paperBlank = useMemo(() => (source ? isBlank(source) : false), [source]);
  const hist = useMemo(() => (base.pixels ? histogram(base.pixels) : null), [base]);

  const venue = (project?.scene.publication ?? emptyPublication()).venue;
  const venueName = venue ? (catalog?.venues.find((v) => v.id === venue)?.name ?? venue) : null;
  /** 부분 보정 잠금: 제출처가 있고, 연구 사진 · 데이터 그래프일 때만(직접 그린 모식도는 손 편집 자유). */
  const locked = Boolean(venue) && LOCKED_CONTENT.includes(spec.content);
  const partialCount = spec.ops.filter(isPartial).length;
  const size = source ? sizeAfter(source.width, source.height, spec.ops) : { width: 1, height: 1 };
  const unit = Math.max(1, Math.min(size.width, size.height));
  const chosen = useMemo(() => new Set(selectedIds), [selectedIds]);
  const selected = useMemo(() => spec.layers.filter((l) => chosen.has(l.id)), [spec.layers, chosen]);
  const single = selected.length === 1 ? selected[0] : null;
  const scene = view.scenes.find((s) => s.id === focus) ?? null;
  const here = useMemo(() => (scene ? layersOf(view.layers, scene.id) : view.layers), [view.layers, scene?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const ghost = useMemo(() => (scene ? view.layers.filter((l) => l.scene !== scene.id) : undefined), [view.layers, scene?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const panning = spaceHeld || tool === "hand" || preview !== null;

  const fit = useCallback(() => {
    const box = stageBox.current;
    if (!box || !shown) return;
    setZoom(clampZoom(Math.min(8, (box.clientWidth - 48) / shown.width, (box.clientHeight - 48) / shown.height)));
  }, [shown]);
  useEffect(() => {
    if (shown && !fitted.current) {
      fitted.current = true;
      fit();
    }
  }, [shown, fit]);

  /** Ctrl + 휠(노트북은 두 손가락 오므리기): 커서 자리를 기준으로 확대 · 축소. 그냥 휠은 화면 옮기기. */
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

  /** 장면 열기: 그 장면이 화면 가운데에 꽉 차게. null 이면 전체 그림으로. */
  const openScene = (id: string | null) => {
    setFocus(id);
    setSelectedIds([]);
    setEditingId(null);
    setNodeEdit(null);
    const s = history.get().scenes.find((x) => x.id === id), box = stageBox.current;
    if (!s || !box) return fit();
    const b = sceneBox(s, history.get().layers, history.get().calibration);
    center.current = b;
    setZoom(clampZoom(Math.min(4, (box.clientWidth - 64) / b.w, (box.clientHeight - 64) / b.h)));
  };
  useLayoutEffect(() => {
    const box = stageBox.current, b = center.current, sheet = page.current;
    if (!box || !b || !sheet) return;
    const outer = box.getBoundingClientRect(), inner = sheet.getBoundingClientRect();
    box.scrollLeft += inner.left - outer.left + (b.x + b.w / 2) * zoom - box.clientWidth / 2;
    box.scrollTop += inner.top - outer.top + (b.y + b.h / 2) * zoom - box.clientHeight / 2;
    center.current = null;
  }, [zoom, focus]);

  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(() => setFlash(null), 3000);
    return () => window.clearTimeout(timer);
  }, [flash]);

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
  const commit = (patch: Partial<ImageEditSpec>) => {
    setPreview(null);
    const now = history.get();
    // 장면을 열어 둔 채 새로 그린 요소는 그 장면의 것
    const known = focus && patch.layers ? new Set(now.layers.map((l) => l.id)) : null;
    const layers = known ? patch.layers!.map((l) => (known.has(l.id) || l.scene ? l : { ...l, scene: focus })) : patch.layers;
    history.commit({ ...now, ...patch, ...(layers ? { layers } : {}) });
  };
  const live = (patch: Partial<ImageEditSpec>) => history.live({ ...history.get(), ...patch });
  /** 보정할 요소: 고른 것 → 열어 둔 장면 → 빈 종이 위에 그린 것 모두. 바탕이 사진이고 아무것도 고르지 않았으면 null(바탕 사진 전체). */
  const toned = selected.length ? selected : scene ? here : paperBlank && spec.layers.length ? spec.layers : null;
  const setAdjust = (patch: Partial<ImageEditSpec["adjust"]>, final = false) => {
    const now = history.get();
    (final ? commit : live)(toned ? { layers: adjustLayers(now.layers, new Set(toned.map((l) => l.id)), patch) } : { adjust: { ...now.adjust, ...patch } });
  };
  const addLayer = (layer: Layer) => {
    commit({ layers: [...history.get().layers, layer] });
    setSelectedIds([layer.id]);
    setTool("select");
  };
  const linkCtx = { cal: spec.calibration };
  /**
   * 레이어 목록 바꾸기 + '따라가기' 연결의 딸린 요소를 같이 옮김. 바뀐 것은 같은 객체가 아닌 것.
   * dragged: 캔버스에서 직접 끄는 중(붙은 글자의 가운데를 다시 맞추지 않음).
   */
  const setLayers = (layers: Layer[], final: boolean, dragged = false) => {
    const { layers: old, links } = history.get();
    const before = new Map(old.map((l) => [l.id, l]));
    const changed = layers.filter((l) => before.get(l.id) !== l).map((l) => l.id);
    const next = followLinks(dragged ? layers : keepCentered(old, layers, links, linkCtx), links, changed, linkCtx);
    if (final) commit({ layers: next });
    else live({ layers: next });
  };
  /** 레이어 여러 개를 한 번에 바꾸기(id 로 찾아 바꿈). */
  const updateLayers = (changed: Layer[], final = true, dragged = false) => {
    const byId = new Map(changed.map((l) => [l.id, l]));
    setLayers(history.get().layers.map((l) => byId.get(l.id) ?? l), final, dragged);
  };
  const updateLayer = (layer: Layer, final = true) => updateLayers([layer], final);
  const removeSelected = () => {
    if (!selectedIds.length) return;
    // 지운 요소에 딸린 연결은 지우고, 지운 요소가 대상인 연결은 남겨서 '대상 없음'으로 알린다
    const s = history.get();
    commit({ layers: s.layers.filter((l) => !chosen.has(l.id)), links: s.links.filter((k) => !chosen.has(k.from)) });
    setSelectedIds([]);
  };
  const groupSelected = () => {
    if (selected.length < 2) return;
    const group = newId("g");
    updateLayers(selected.map((l) => ({ ...l, group })));
  };
  const ungroupSelected = () => updateLayers(selected.filter((l) => l.group).map((l) => ({ ...l, group: null })));
  const setLinks = (links: LayerLink[]) => commit({ links });
  const statuses = useMemo(() => Object.fromEntries(view.links.map((k) => [k.id, linkStatus(k, view.layers, { cal: view.calibration })])) as Record<string, LinkStatus>,
    [view.links, view.layers, view.calibration]);
  const brokenCount = Object.values(statuses).filter((s) => s !== "ok").length;
  const paste = (items: Layer[], offset: number) => {
    if (!items.length) return;
    // 복사본은 새 묶음으로(원래 묶음에 섞이지 않게)
    const groups = new Map<string, string>();
    const regroup = (g: string | null | undefined) => (g ? (groups.get(g) ?? (groups.set(g, newId("g")), groups.get(g)!)) : null);
    const copies = items.map((l) => ({ ...shiftLayer(l, offset, offset), id: newId(l.kind), locked: false, group: regroup(l.group) }) as Layer);
    commit({ layers: [...history.get().layers, ...copies] });
    setSelectedIds(copies.map((l) => l.id));
  };
  /** 그림 모양을 바꾸는 편집(자르기 · 회전 · 뒤집기 · 여백): 레이어도 같이 옮긴다. */
  const addGeometry = (op: EditOp) => {
    const s = history.get();
    const at = (x: number, y: number) => movePoint({ x, y }, op, size.width, size.height);
    const scenes = s.scenes.map((c) => moveScene(c, at));
    commit({ ops: [...s.ops, op], layers: s.layers.map((l) => moveLayer(l, op, size.width, size.height)), scenes });
  };
  const addPartial = (op: EditOp) => {
    if (locked) return setNotice(t("ie.lockedTool"));
    commit({ ops: [...history.get().ops, op] });
  };
  const setStyleValue = (key: StyleKey, value: Style[StyleKey], final: boolean) => {
    setStyle((s) => ({ ...s, [key]: value }));
    if (!selected.length) return;
    // 명암이 있는 입체 그림은 칠 · 색을 바꿔도 밝고 어두운 차이를 지킨다
    const shade = (key === "fill" || key === "color") && typeof value === "string" && isShaded(selected) ? reshade(selected, value) : null;
    updateLayers(selected.map((l) => (shade ? shade(l) : withStyle(l, key, value))), final);
  };
  /** 글자 고치기 끝: 비었으면 지운다. */
  const finishText = (id: string | null) => {
    if (id) return setEditingId(id);
    history.settle();
    const empty = history.get().layers.find((l) => l.id === editingId && l.kind === "text" && !l.text.trim());
    if (empty) {
      const s = history.get();
      commit({ layers: s.layers.filter((l) => l.id !== empty.id), links: s.links.filter((k) => k.from !== empty.id) });
      setSelectedIds([]);
    }
    setEditingId(null);
  };
  const base1 = { name: "", visible: true, locked: false, opacity: style.opacity };
  const pickTool = (k: Tool) => {
    setTool(k);
    setNodeEdit(null);
    setCloneSource(null);
    setNotice(null);
    if (k === "measure") setTab("history");
  };

  const onClick = (which: Tool, at: Pt) => {
    if (which === "text" || which === "label") {
      const label = which === "label";
      const layer: Layer = { ...base1, id: newId("text"), kind: "text", x: at.x, y: at.y, text: label ? nextPanelLetter(history.get().layers) : t("ie.newText"),
        size: label ? Math.max(style.size, Math.round(unit / 10)) : style.size, color: style.color, bold: label || style.bold, italic: style.italic,
        font: style.font, background: style.background };
      commit({ layers: [...history.get().layers, layer] });
      setSelectedIds([layer.id]);
      if (!label) setEditingId(layer.id); // 글자는 만들자마자 바로 입력
      return;
    }
    if (which === "scale_bar") {
      const cal = history.get().calibration;
      if (!cal) {
        setNotice(t("ie.needCalibration"));
        return pickTool("measure");
      }
      return addLayer({ ...base1, id: newId("bar"), kind: "scale_bar", x: at.x, y: at.y, length: niceLength(size.width, cal),
        thickness: Math.max(3, Math.round(unit / 80)), color: style.color, label_size: Math.max(10, Math.round(unit / 25)), show_label: true });
    }
    if (which === "eyedropper" && shown) {
      const x = Math.min(shown.width - 1, Math.max(0, Math.floor(at.x)));
      const y = Math.min(shown.height - 1, Math.max(0, Math.floor(at.y)));
      const i = (y * shown.width + x) * 4;
      const color = `#${hex2(shown.data[i])}${hex2(shown.data[i + 1])}${hex2(shown.data[i + 2])}`;
      setStyleValue("color", color, true);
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
      const layer: Layer = { ...base1, id: newId(which), kind: which, x1: a.x, y1: a.y, x2: b.x, y2: b.y, color: style.color, width: style.width,
        head: which === "arrow" ? style.head : 0, dash: style.dash, both: which === "arrow" && style.both };
      // 도형 위에서 시작하거나 끝나면 그 도형에 연결(도형을 옮기면 끝이 따라감)
      const s = history.get();
      const links = (["start", "end"] as const).flatMap((end) => {
        const target = targetAt(end === "start" ? a : b, s.layers, layer.id, linkCtx, 2, size.width * size.height);
        return target ? [makeLink(newId("link"), layer, target, end, linkCtx)] : [];
      });
      commit({ layers: [...s.layers, layer], links: [...s.links, ...links] });
      setSelectedIds([layer.id]);
      return setTool("select");
    }
    if (which === "shape") {
      return addLayer({ ...base1, id: newId("path"), kind: "path", d: shapeD(style.shape, r), color: style.color, width: style.width, fill: style.fill, dash: style.dash });
    }
    if (which === "rect" || which === "ellipse") return addLayer({ ...base1, id: newId(which), kind: which, ...r, color: style.color, width: style.width, fill: style.fill });
    if (which === "inset") {
      if (r.w < 2 || r.h < 2) return;
      // 고른 곳 오른쪽(모자라면 왼쪽)에 3배 크기로, 그림 폭의 40% 를 넘지 않게
      const w = Math.min(r.w * 3, size.width * 0.4);
      const h = (w * r.h) / r.w;
      const right = r.x + r.w + 20;
      const x = right + w <= size.width ? right : Math.max(0, r.x - 20 - w);
      const y = Math.max(0, Math.min(r.y, size.height - h));
      return addLayer({ ...base1, id: newId("inset"), kind: "inset", sx: r.x, sy: r.y, sw: r.w, sh: r.h, x, y, w, color: "#ffffff", width: style.width, show_source: true });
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

  /** 펜으로 다 찍음: 닫힌 모양이면 칠 색도. */
  const onPen = (points: Pt[], closed: boolean) =>
    addLayer({ ...base1, id: newId("path"), kind: "path", d: penD(points, closed), color: style.color, width: Math.max(style.width, 1), fill: closed ? style.fill : null, dash: style.dash });

  /** 점 고치기: 네모 · 동그라미 · 선은 먼저 같은 모양의 패스로 바꾼다(실행 취소 하나). */
  const startNodeEdit = (edit: NodeEdit | null) => {
    if (!edit) return setNodeEdit(null);
    const layer = history.get().layers.find((l) => l.id === edit.id);
    if (!layer || layer.locked) return;
    if (layer.kind !== "path") {
      const path = toPath(layer);
      if (!path) return;
      updateLayer(path);
    }
    setSelectedIds([edit.id]);
    setNodeEdit(edit);
  };

  /** 고른 것들을 한꺼번에 뒤집기 · 90° 돌리기(고른 것들을 감싸는 상자의 가운데 기준). */
  const turnSelected = (how: "flipH" | "flipV" | "rot90" | "rot270") => {
    const box = unionBox(selected.map((l) => layerBox(l, spec.calibration)));
    if (!box) return;
    const cx = box.x + box.w / 2, cy = box.y + box.h / 2;
    const change: Change = how === "rot90" || how === "rot270" ? { kind: "rotate", cx, cy, deg: how === "rot90" ? 90 : -90 } : { kind: "scale", ox: cx, oy: cy, sx: how === "flipH" ? -1 : 1, sy: how === "flipV" ? -1 : 1 };
    updateLayers(selected.map((l) => transformLayer(l, change)));
  };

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
      if (e.key === "?") return setHelp((v) => !v);
      if (mod && k === "z") {
        e.preventDefault();
        return e.shiftKey ? history.redo() : history.undo();
      }
      if (mod && k === "y") { e.preventDefault(); return history.redo(); }
      if (mod && k === "0") { e.preventDefault(); return fit(); }
      if (mod && k === "1") { e.preventDefault(); return setZoom(1); }
      if (mod && (k === "=" || k === "+")) { e.preventDefault(); return setZoom((z) => clampZoom(z * 1.25)); }
      if (mod && k === "-") { e.preventDefault(); return setZoom((z) => clampZoom(z / 1.25)); }
      if (mod && k === "g") {
        e.preventDefault();
        return e.shiftKey ? ungroupSelected() : groupSelected();
      }
      if (mod && k === "a") { e.preventDefault(); return setSelectedIds(here.filter((l) => !l.locked).map((l) => l.id)); }
      if (mod && k === "c") { clipboard.current = selected; return; }
      if (mod && k === "v") { e.preventDefault(); return paste(clipboard.current, 20); }
      if (mod && k === "d") { e.preventDefault(); return paste(selected, 20); }
      if ((e.key === "Delete" || e.key === "Backspace") && nodeEdit?.node != null) {
        const layer = spec.layers.find((l) => l.id === nodeEdit.id);
        if (layer?.kind === "path") {
          updateLayer({ ...layer, d: formatPath(deleteNode(parsePath(layer.d), nodeEdit.node)) });
          setNodeEdit({ ...nodeEdit, node: null });
        }
        return;
      }
      if ((e.key === "Delete" || e.key === "Backspace") && selectedIds.length) return removeSelected();
      if (e.key === "Enter" && selected.length === 1 && selected[0].kind === "text") { e.preventDefault(); return setEditingId(selected[0].id); }
      if (e.key.startsWith("Arrow") && selected.length) {
        e.preventDefault();
        const step = e.shiftKey ? 10 : 1;
        const dx = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
        const dy = e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0;
        return updateLayers(selected.map((l) => shiftLayer(l, dx, dy)));
      }
      if (e.key === "Escape") {
        if (nodeEdit) return setNodeEdit(null);
        setCloneSource(null);
        setMeasure(null);
        setSelectedIds([]);
        setHelp(false);
        return setTool("select");
      }
      const next = KEYS[k];
      if (next && !mod && !(PARTIAL_TOOLS.includes(next) && locked)) pickTool(next);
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

  const download = async (format: ExportFormat, only?: string) => {
    setBusy(format);
    setError(null);
    try {
      if (only) {
        // 요소를 장면 밖으로 옮겼을 수 있으니, 장면 자리를 지금 모습에 맞춘 뒤 그만큼만 내보낸다
        const s = history.get();
        history.amend({ ...s, scenes: s.scenes.map((c) => {
          if (c.id !== only) return c;
          const b = sceneBox(c, s.layers, s.calibration), x = Math.max(0, b.x), y = Math.max(0, b.y);
          return { ...c, x, y, w: Math.max(1, Math.min(size.width, b.x + b.w) - x), h: Math.max(1, Math.min(size.height, b.y + b.h) - y) };
        }) });
      }
      await save();
      const { buffer } = await binary(`/image-docs/${docId}/export?format=${format}${only ? `&scene=${only}` : ""}`);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([buffer]));
      a.download = `${name.trim() || "image"}${only ? `_${history.get().scenes.findIndex((c) => c.id === only) + 1}` : ""}${format === "json" ? "_edit_record.json" : `.${format}`}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  /** 장면마다 그림 한 장씩 따로 만든다(원래 그림은 그대로). 다 만들면 첫 장을 연다. */
  const separate = async (only: string[] | null) => {
    if (!doc) return;
    setPaging({ done: 0, all: only?.length ?? spec.scenes.length });
    setError(null);
    try {
      await save();
      const made = await makePages({ ...doc, name: name.trim() || doc.name }, history.get(), size, paperBlank, only, (done, all) => setPaging({ done, all }));
      setPageRound((n) => n + 1);
      if (made[0]) router.push(`/figure/image/${made[0].id}`);
    } catch (e) {
      setError(e);
    } finally {
      setPaging(null);
    }
  };

  // 화면 옮기기(스페이스 + 끌기, 손 도구)
  const onPanDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!(spaceHeld || tool === "hand") || !stageBox.current) return;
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

  // 자르거나 돌린 뒤에는 원본과 자리가 달라져 겹쳐 볼 수 없다
  const moved = spec.ops.some((op) => op.kind === "crop" || op.kind === "rotate" || op.kind === "flip" || op.kind === "pad");

  if (!doc || !source) return <div className="p-4 text-muted">{error ? tError(error) : t("common.loading")}</div>;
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
  const tabs: { key: Tab; label: string; title?: string }[] = [
    { key: "scenes", label: t("sc.tab") },
    { key: "design", label: t("ds.tab") }, { key: "links", label: brokenCount ? `${t("lk.tab")} ⚠${brokenCount}` : t("lk.tab") }, { key: "adjust", label: t("ie.tab.adjust") }, { key: "history", label: t("ie.tab.history"), title: t("ie.tab.historyHelp") }, { key: "draw", label: t("ft.schematicTab") },
    { key: "export", label: t("ie.tab.export"), title: t("ie.tab.exportHelp") },
  ];

  return (
    <LayerProject.Provider value={doc.project_id}>
    <div className="flex h-dvh flex-col bg-bg text-ink">
      {/* 위 막대 */}
      <header className="flex h-10 shrink-0 items-center gap-2 border-b border-line bg-panel px-3 text-[12px]">
        <Link href="/figure" className="text-[11px] text-accent hover:underline">← {t("nav.figure")}</Link>
        <div className="w-52"><TextInput value={name} maxLength={120} onChange={(e) => setName(e.target.value)} aria-label={t("common.name")} /></div>
        <Button variant="ghost" disabled={!history.canUndo} onClick={history.undo} title="Ctrl+Z">↶ {t("ie.undo")}</Button>
        <Button variant="ghost" disabled={!history.canRedo} onClick={history.redo} title="Ctrl+Y">↷ {t("ie.redo")}</Button>
        <span className="num text-muted">{size.width} × {size.height} px</span>
        <div className="ml-2 flex items-center gap-0.5">
          <Button variant="ghost" onClick={() => setZoom((z) => clampZoom(z / 1.25))} title="Ctrl+-">−</Button>
          <span className="num w-11 text-center">{Math.round(zoom * 100)}%</span>
          <Button variant="ghost" onClick={() => setZoom((z) => clampZoom(z * 1.25))} title="Ctrl++">+</Button>
          <Button variant="ghost" onClick={fit} title="Ctrl+0">{t("ie.fit")}</Button>
          <Button variant="ghost" onClick={() => setZoom(1)} title="Ctrl+1">100%</Button>
        </div>
        {spec.origin ? (
          <Button active={compare !== null} disabled={moved} title={moved ? t("vi.compareMoved") : t("vi.compareHelp")} onClick={() => setCompare((v) => (v === null ? 50 : null))}>{t("vi.compare")}</Button>
        ) : null}
        <button type="button" onClick={() => setTab("export")}
          title={venue ? t("ie.venueChip", { venue: venueName ?? "" }) : t("ie.freeChip")}
          className={`ml-auto max-w-72 truncate whitespace-nowrap rounded border px-2 py-0.5 text-[11px] ${venue ? "border-warn/60 text-warn" : "border-ok/60 text-ok"}`}>
          {venue ? t("ie.venueChip", { venue: venueName ?? "" }) : t("ie.freeChip")}
        </button>
        <span className="shrink-0 whitespace-nowrap text-muted">{state === "saving" ? t("ie.saving") : state === "error" ? t("ie.saveFailed") : t("ie.saved")}</span>
        <Button variant="primary" disabled={busy !== null || (locked && partialCount > 0)} onClick={() => void download("png")}>{t("ie.exportPng")}</Button>
      </header>

      <SetBar key={pageRound} docId={docId} of={spec.set?.of ?? docId} onLeave={save} onShow={fit} onError={setError} />

      <OptionsBar tool={tool} layers={spec.layers} selected={selected} onSelect={setSelectedIds} style={style} unit={spec.calibration?.unit ?? null}
        onStyle={setStyleValue} onLayer={updateLayer} onSettle={history.settle}
        onAlign={(how) => setLayers(alignLayers(spec.layers, selectedIds, how, size.width, size.height, spec.calibration), true)}
        onDuplicate={() => paste(selected, 20)} onDelete={removeSelected}
        nodeEditing={nodeEdit !== null} onTurn={turnSelected} onDesigns={() => setTab("design")}
        onNodeEdit={() => (nodeEdit ? setNodeEdit(null) : single && startNodeEdit({ id: single.id, node: null }))}
        onToPath={() => updateLayers(selected.flatMap((l) => toPath(l) ?? []))} />

      <div className="flex min-h-0 flex-1">
        <Toolbar tool={tool} locked={locked} color={style.color} onTool={pickTool} onColor={(c) => setStyleValue("color", c, true)} onHelp={() => setHelp((v) => !v)} />

        {/* 가운데 캔버스 */}
        <main className="relative flex min-w-0 flex-1 flex-col">
          {scene ? (
            <div className="flex shrink-0 items-center gap-2 border-b border-accent/50 bg-accent/10 px-3 py-1.5 text-[12px]">
              <b className="truncate">{t("sc.editing", { n: view.scenes.indexOf(scene) + 1, name: sceneName(scene, view.layers) })}</b>
              <Button className="ml-auto" onClick={() => openScene(null)}>{t("sc.all")}</Button>
            </div>
          ) : null}
          {shown && !drawAnyway && !preview && isBlankPage(spec, shown) ? <EmptyPage projectId={doc.project_id} onDraw={() => setDrawAnyway(true)} /> : null}
          <ImportNotice spec={spec} onCompare={() => setCompare(50)}
            onClose={() => spec.origin && history.amend({ ...history.get(), origin: { ...spec.origin, checked: true } })} />
          {/* 캔버스 위에 뜨는 알림 · 축척 입력 · 단축키 */}
          <div className="pointer-events-none relative z-10 flex h-0 translate-y-2 flex-col items-center gap-1 px-4">
            {preview ? <div className="rounded bg-accent px-3 py-1 text-[12px] text-accent-ink shadow">{t("ie.previewing")}</div> : null}
            {notice ? (
              <div className="pointer-events-auto flex items-center gap-2 rounded border border-warn/60 bg-panel px-3 py-1.5 text-[12px] shadow-lg">
                {notice}<button type="button" className="text-muted hover:text-ink" onClick={() => setNotice(null)}>✕</button>
              </div>
            ) : null}
            {base.failed ? <div className="rounded border border-err/60 bg-panel px-3 py-1.5 text-[12px] text-err shadow-lg">{t("error.image_op_outside", { index: base.failed.index + 1, kind: base.failed.kind })}</div> : null}
            {brokenCount && !preview ? (
              <button type="button" onClick={() => setTab("links")} className="pointer-events-auto rounded border border-err/70 bg-panel px-3 py-1 text-[12px] text-err shadow-lg">
                ⚠ {t("lk.brokenCount", { count: brokenCount })}
              </button>
            ) : null}
            {locked && partialCount ? <div className="rounded border border-err/60 bg-panel px-3 py-1.5 text-[12px] text-err shadow-lg">{t("ie.lockedExisting", { count: partialCount, venue: venueName ?? "" })}</div> : null}
          </div>
          <div ref={stageBox} onPointerDown={onPanDown} onPointerMove={onPanMove} onPointerUp={onPanUp} onPointerCancel={onPanUp}
            className="min-h-0 flex-1 overflow-auto bg-[#1b1e23]"
            style={{ cursor: spaceHeld || tool === "hand" ? (grabbing ? "grabbing" : "grab") : undefined }}>
            {shown ? (
              <div className="flex min-h-full min-w-full w-fit items-center justify-center p-6">
                <div ref={page} className={`relative bg-[repeating-conic-gradient(#3a3f47_0%_25%,#2d3138_0%_50%)] bg-[length:16px_16px] shadow-[0_2px_16px_rgba(0,0,0,0.5)] ${preview ? "ring-2 ring-accent" : ""}`}>
                  <Stage image={shown} zoom={zoom} layers={here} ghost={ghost} calibration={view.calibration} selectedIds={preview ? [] : selectedIds} tool={tool} panning={panning}
                    cloneSource={cloneSource} editingId={editingId} nodeEdit={preview ? null : nodeEdit} onNodeEdit={startNodeEdit} onPen={onPen} links={scene ? view.links.filter((k) => here.some((l) => l.id === k.from)) : view.links} statuses={statuses}
                    onSelect={(ids) => { setSelectedIds(ids); if (nodeEdit && !ids.includes(nodeEdit.id)) setNodeEdit(null); }} onLayers={(changed, final) => (final ? history.settle() : updateLayers(changed, false, !editingId))}
                    onDrawn={onDrawn} onClick={onClick} onHover={setHover} onEditText={finishText} />
                  {compare !== null && spec.origin && !moved ? <OriginalOverlay projectId={doc.project_id} origin={spec.origin} at={compare} /> : null}
                </div>
              </div>
            ) : null}
          </div>

          {compare !== null && !moved ? <CompareBar at={compare} onAt={setCompare} onClose={() => setCompare(null)} /> : null}
          {measure ? (
            <div className="absolute right-3 top-3 w-72 rounded border border-accent/60 bg-panel p-3 text-[12px] shadow-xl">
              <div className="mb-1 font-semibold">{t("ie.measureTitle")}</div>
              <p className="mb-2 text-[11px] text-muted">{t("ie.measureHelp", { px: measure.px.toFixed(1) })}</p>
              <div className="flex items-center gap-1">
                <TextInput type="number" min={0} step="any" autoFocus value={measure.length} placeholder={t("ie.realLength")} onChange={(e) => setMeasure({ ...measure, length: e.target.value })} />
                <div className="w-20"><Select value={measure.unit} onChange={(e) => setMeasure({ ...measure, unit: e.target.value })}>{UNITS.map((u) => <option key={u}>{u}</option>)}</Select></div>
              </div>
              <div className="mt-2 flex gap-1">
                <Button variant="primary" disabled={!(Number(measure.length) > 0)} onClick={() => {
                  commit({ calibration: { pixel_size: Number(measure.length) / measure.px, unit: measure.unit } });
                  setMeasure(null);
                  setNotice(null);
                  pickTool("scale_bar");
                }}>{t("ie.setScale")}</Button>
                <Button variant="ghost" onClick={() => setMeasure(null)}>{t("common.cancel")}</Button>
              </div>
            </div>
          ) : null}
          {help ? (
            <div className="absolute left-3 top-3 w-80 rounded border border-line bg-panel p-3 text-[12px] shadow-xl">
              <div className="mb-1 flex items-center font-semibold">{t("ie.shortcutsTitle")}
                <button type="button" className="ml-auto text-muted hover:text-ink" onClick={() => setHelp(false)}>✕</button></div>
              <ul className="space-y-0.5 text-[11px]">
                {t("ie.shortcuts").replace(/^[^:：]*[:：]\s*/, "").split(" · ").map((s) => <li key={s}>{s}</li>)}
                <li>{t("ie.shortcutsExtra")}</li>
              </ul>
            </div>
          ) : null}

          <EditByWords<ImageEditSpec> projectId={async () => doc.project_id} target="image" doc={spec}
            context={{ width: size.width, height: size.height, selected_ids: selectedIds.length || !scene ? selectedIds : here.map((l) => l.id), calibration_unit: spec.calibration?.unit ?? null }}
            locked={Boolean(venue)} lockedReason={t("ie.aiLocked", { venue: venueName ?? "" })} placeholder={t("ie.aiPlaceholder")}
            onPreview={(p) => setPreview(p ? normalize(p) : null)}
            onApply={(p) => {
              commit({ layers: normalize(p).layers, adjust: normalize(p).adjust, dpi: p.dpi });
              setSelectedIds([]);
            }} />
          <div className="num flex h-6 shrink-0 items-center gap-3 border-t border-line bg-panel px-3 text-[11px] text-muted">
            <span className="truncate">{nodeEdit ? t("ie.nodeHint") : tool === "pen" ? t("ie.penHint") : info ?? (cloneSource ? t("ie.cloneHint") : t("ie.infoIdle"))}</span>
            {flash ? <span className="shrink-0 text-ink">{flash}</span> : null}
            <span className="ml-auto shrink-0">{t("ie.selectedCount", { count: selectedIds.length })}</span>
          </div>
        </main>

        {/* 오른쪽: 탭 + 레이어(늘 같은 자리) */}
        <aside className="flex w-[22rem] shrink-0 flex-col border-l border-line bg-panel text-[12px]">
          <div className="flex shrink-0 border-b border-line">
            {tabs.map((x) => (
              <button key={x.key} type="button" title={x.title} onClick={() => setTab(x.key)}
                className={`flex-auto whitespace-nowrap px-0.5 py-1.5 text-[12px] ${tab === x.key ? "border-b-2 border-accent text-ink" : "text-muted hover:text-ink"}`}>{x.label}</button>
            ))}
          </div>
          <div className="min-h-0 flex-[3] overflow-y-auto">
            {tab === "scenes" ? (
              <ScenesPanel projectId={doc.project_id} spec={spec} size={size} focus={scene?.id ?? null} selectedIds={selectedIds} onFocus={openScene} paging={paging} onSeparate={(ids) => void separate(ids)} exporting={busy !== null}
                onPart={({ layers, links, scenes }) => commit({ layers, links, scenes })} onLive={(l) => updateLayer(l, false)} onSettle={history.settle}
                onExport={(id, format) => void download(format, id)} />
            ) : null}
            {tab === "design" ? (
              <DesignPanel layers={spec.layers} selectedIds={selectedIds} calibration={spec.calibration}
                onPreview={(layers) => setPreview(layers ? { ...history.get(), layers } : null)}
                onApply={(layers) => setLayers(layers, true)} />
            ) : null}
            {tab === "links" ? (
              <LinksPanel layers={spec.layers} links={spec.links} statuses={statuses} selectedIds={selectedIds}
                onGroup={groupSelected} onUngroup={ungroupSelected}
                onConnect={() => selected.length === 2 && setLinks([...spec.links, linkPair(selected[0], selected[1], linkCtx, newId("link"))])}
                onAuto={() => {
                  const found = findLinks(spec.layers, spec.links, linkCtx, size.width * size.height, () => newId("link"));
                  if (found.length) setLinks([...spec.links, ...found]);
                  setFlash(t("lk.autoDone", { count: found.length }));
                }}
                onMode={(id, mode) => setLinks(spec.links.map((k) => (k.id === id ? { ...k, mode } : k)))}
                onReattach={(id) => {
                  const k = spec.links.find((x) => x.id === id);
                  const from = spec.layers.find((l) => l.id === k?.from), to = spec.layers.find((l) => l.id === k?.to);
                  if (k && from && to) updateLayer(snapDependent(from, k, to, linkCtx));
                }}
                onRemove={(id) => setLinks(spec.links.filter((k) => k.id !== id))}
                onPick={(ids) => { setTool("select"); setSelectedIds(ids); }} />
            ) : null}
            {tab === "adjust" ? (
              <AdjustPanel scope={{ kind: selected.length ? "selected" : scene ? "scene" : toned ? "drawn" : "photo", count: toned?.length ?? 0 }} onTurn={turnSelected}
                paperToned={paperBlank && paperToned(spec)} onPaperReset={() => commit({ adjust: { ...NEUTRAL } })}
                adjust={toned ? { ...NEUTRAL, ...toned.find((l) => l.adjust)?.adjust } : spec.adjust} hist={hist} onAdjust={setAdjust} onSettle={history.settle}
                onAuto={() => base.pixels && setAdjust(autoLevels(base.pixels), true)} onGeometry={addGeometry} />
            ) : null}
            {tab === "history" ? (
              <HistoryPanel ops={spec.ops} locked={locked} calibration={spec.calibration} onOps={(ops) => commit({ ops })} onLiveOps={(ops) => live({ ops })}
                onSettle={history.settle} onCalibration={(calibration) => commit({ calibration })} onMeasure={() => pickTool("measure")} />
            ) : null}
            {tab === "draw" ? (
              <TextToDoc<ImageEditSpec> projectId={async () => doc.project_id} task="text_to_schematic" doc={spec}
                context={{ width: size.width, height: size.height }} locked={Boolean(venue)} lockedReason={t("ie.aiLocked", { venue: venueName ?? "" })}
                about={t("ft.schematicAbout")} placeholder={t("ft.schematicPlaceholder")}
                onPreview={(p) => setPreview(p ? normalize(p) : null)}
                onApply={(p) => {
                  commit({ layers: normalize(p).layers });
                  setSelectedIds([]);
                }} />
            ) : null}
            {tab === "export" ? (
              <ExportPanel venue={venue} venues={(catalog?.venues ?? []).flatMap((v) => (v.id ? [{ id: v.id, name: v.name }] : []))} content={spec.content} locked={locked} partialCount={partialCount} size={size} dpi={spec.dpi}
                busy={busy} warnings={warnings} error={error ? tError(error) : null} onVenue={(v) => void setVenue(v)} onContent={(content) => commit({ content })}
                onDpi={(dpi) => commit({ dpi })} onExport={(f) => void download(f)} />
            ) : null}
          </div>
          <div className="flex min-h-[180px] flex-[2] flex-col border-t border-line">
            <LayersPanel layers={here} selectedIds={selectedIds} calibration={spec.calibration}
              onPick={(id, additive) => {
                setTool("select");
                setSelectedIds((ids) => (additive ? (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]) : [id]));
              }}
              onLayer={(l) => {
                updateLayer(l);
                if (l.locked) setSelectedIds((ids) => ids.filter((x) => x !== l.id));
              }}
              onOrder={(how) => commit({ layers: reorder(spec.layers, selectedIds, how) })} />
          </div>
        </aside>
      </div>
    </div>
    </LayerProject.Provider>
  );
}
