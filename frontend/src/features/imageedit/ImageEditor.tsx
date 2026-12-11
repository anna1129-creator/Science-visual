"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Notice, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { binary } from "@/lib/api/client";
import { imageDocs, projects as projectApi } from "@/lib/api/endpoints";
import type { Project } from "@/lib/api/types";
import { useVenueCatalog } from "@/features/editor/publication/publication";
import { emptyPublication } from "@/features/editor/state/defaults";
import { moveLayer, newId, nextPanelLetter, niceLength } from "./geometry";
import { applyAdjust, applyOps, OpOutside, sizeAfter, type Pixels } from "./pixels";
import { DRAG_TOOLS, dragBox, Stage, type Pt, type Tool } from "./Stage";
import { ToolIcon } from "./ToolIcon";
import { CONTENT_KINDS, emptySpec, isPartial, LOCKED_CONTENT, NEUTRAL, type EditOp, type ImageDoc, type ImageEditSpec, type Layer } from "./types";
import { useHistory } from "./useHistory";

const SAVE_MS = 600;
const SWATCHES = ["#000000", "#ffffff", "#e5484d", "#2f81f7", "#f5d90a", "#30a46c"];
const UNITS = ["nm", "µm", "mm", "Å", "m"];
const SHAPE_TOOLS: Tool[] = ["select", "text", "label", "arrow", "line", "rect", "ellipse", "scale_bar"];
const IMAGE_TOOLS: Tool[] = ["crop", "measure"];
const PARTIAL_TOOLS: Tool[] = ["region_adjust", "erase", "clone"];
const KEYS: Partial<Record<string, Tool>> = { v: "select", t: "text", a: "arrow", l: "line", r: "rect", e: "ellipse", c: "crop" };
const SHORTCUT = Object.fromEntries(Object.entries(KEYS).map(([k, v]) => [v, k.toUpperCase()])) as Partial<Record<Tool, string>>;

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

function Section({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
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

/** 그림 파일 편집기: 왼쪽 도구 · 가운데 캔버스 · 오른쪽 제출처 · 보정 · 레이어 · 편집 기록 · 내보내기. */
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
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  const [cloneSource, setCloneSource] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  const [measure, setMeasure] = useState<{ px: number; length: string; unit: string } | null>(null);
  const [notice, setNotice] = useState<MessageKey | null>(null);
  const [state, setState] = useState<"saved" | "saving" | "error">("saved");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const loaded = useRef(false);
  const stageBox = useRef<HTMLDivElement>(null);
  const catalog = useVenueCatalog();

  // 불러오기: 문서 → 원본 PNG → 프로젝트(제출처)
  useEffect(() => {
    void (async () => {
      try {
        const d = await imageDocs.get(docId);
        setDoc(d);
        setName(d.name);
        history.reset({ ...emptySpec(), ...d.spec });
        const [{ buffer, headers }, p] = await Promise.all([imageDocs.source(docId), projectApi.get(d.project_id)]);
        setWarnings((headers.get("X-Image-Warnings") ?? "").split(",").filter(Boolean));
        const pixels = await decode(buffer);
        setSource(pixels);
        setProject(p);
        const box = stageBox.current;
        if (box) setZoom(Math.min(1, Math.max(0.05, Math.min((box.clientWidth - 40) / pixels.width, (box.clientHeight - 40) / pixels.height))));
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
    if (!source) return { pixels: null, failed: null as OpOutside | null };
    try {
      return { pixels: applyOps(source, spec.ops), failed: null };
    } catch (e) {
      if (e instanceof OpOutside) return { pixels: null, failed: e };
      throw e;
    }
  }, [source, opsKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = useMemo(() => (base.pixels ? applyAdjust(base.pixels, spec.adjust) : null), [base, spec.adjust]);

  const venue = (project?.scene.publication ?? emptyPublication()).venue;
  const venueName = venue ? (catalog?.venues.find((v) => v.id === venue)?.name ?? venue) : null;
  /** 잠금: 제출처가 있고, 연구 사진 · 데이터 그래프일 때만(직접 그린 모식도는 손 편집 자유). */
  const locked = Boolean(venue) && LOCKED_CONTENT.includes(spec.content);
  const partialCount = spec.ops.filter(isPartial).length;
  const size = source ? sizeAfter(source.width, source.height, spec.ops) : { width: 1, height: 1 };
  const unit = Math.max(1, Math.min(size.width, size.height));
  const selected = spec.layers.find((l) => l.id === selectedId) ?? null;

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
  const addLayer = (layer: Layer) => {
    commit({ layers: [...history.get().layers, layer] });
    setSelectedId(layer.id);
    setTool("select");
  };
  const updateLayer = (layer: Layer, final = true) => {
    const layers = history.get().layers.map((l) => (l.id === layer.id ? layer : l));
    if (final) commit({ layers });
    else live({ layers });
  };
  const removeLayer = (id: string) => {
    commit({ layers: history.get().layers.filter((l) => l.id !== id) });
    setSelectedId(null);
  };
  /** 그림 모양을 바꾸는 편집(자르기 · 회전 · 뒤집기): 레이어도 같이 옮긴다. */
  const addGeometry = (op: EditOp) => {
    const s = history.get();
    commit({ ops: [...s.ops, op], layers: s.layers.map((l) => moveLayer(l, op, size.width, size.height)) });
  };
  const addPartial = (op: EditOp) => {
    if (locked) return setNotice("ie.lockedTool");
    commit({ ops: [...history.get().ops, op] });
  };
  const base1 = { name: "", visible: true, opacity: 1 };
  const strokeW = Math.max(2, Math.round(unit / 200));

  const onClick = (which: Tool, at: Pt) => {
    if (which === "text" || which === "label") {
      const label = which === "label";
      return addLayer({ ...base1, id: newId("text"), kind: "text", x: at.x, y: at.y, text: label ? nextPanelLetter(history.get().layers) : t("ie.newText"),
        size: Math.max(12, Math.round(unit / (label ? 10 : 18))), color: "#000000", bold: label });
    }
    if (which === "scale_bar") {
      const cal = history.get().calibration;
      if (!cal) {
        setNotice("ie.needCalibration");
        return setTool("measure");
      }
      return addLayer({ ...base1, id: newId("bar"), kind: "scale_bar", x: at.x, y: at.y, length: niceLength(size.width, cal),
        thickness: Math.max(3, Math.round(unit / 80)), color: "#ffffff", label_size: Math.max(10, Math.round(unit / 25)), show_label: true });
    }
    if (which === "clone" && cloneSource) {
      addPartial({ kind: "clone", ...cloneSource, dx: at.x - cloneSource.w / 2, dy: at.y - cloneSource.h / 2 });
      setCloneSource(null);
    }
  };

  const onDrawn = (which: Tool, a: Pt, b: Pt) => {
    const r = dragBox(a, b);
    if (which === "line" || which === "arrow") {
      return addLayer({ ...base1, id: newId(which), kind: which, x1: a.x, y1: a.y, x2: b.x, y2: b.y, color: "#000000", width: strokeW, head: which === "arrow" ? strokeW * 5 : 0 });
    }
    if (which === "rect" || which === "ellipse") return addLayer({ ...base1, id: newId(which), kind: which, ...r, color: "#e5484d", width: strokeW, fill: null });
    if (which === "crop") {
      addGeometry({ kind: "crop", ...r });
      return setTool("select");
    }
    if (which === "measure") return setMeasure({ px: Math.hypot(b.x - a.x, b.y - a.y), length: "", unit: history.get().calibration?.unit ?? "µm" });
    if (which === "region_adjust") return addPartial({ kind: "region_adjust", ...r, brightness: 20, contrast: 0 });
    if (which === "erase") return addPartial({ kind: "erase", ...r, color: "#ffffff" });
    if (which === "clone") return setCloneSource(r);
  };

  // 단축키: Ctrl+Z · Ctrl+Y(Shift+Ctrl+Z) · Delete · 도구 글자
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        return e.shiftKey ? history.redo() : history.undo();
      }
      if (mod && e.key.toLowerCase() === "y") {
        e.preventDefault();
        return history.redo();
      }
      if ((e.key === "Delete" || e.key === "Backspace") && selectedId) return removeLayer(selectedId);
      if (e.key === "Escape") {
        setCloneSource(null);
        setMeasure(null);
        return setTool("select");
      }
      const k = KEYS[e.key.toLowerCase()];
      if (k && !mod) setTool(k);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // 매번 최신 값으로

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
          <Button onClick={() => setZoom((z) => Math.max(0.05, z / 1.25))}>−</Button>
          <span className="num w-12 text-center">{Math.round(zoom * 100)}%</span>
          <Button onClick={() => setZoom((z) => Math.min(8, z * 1.25))}>+</Button>
          <Button variant="ghost" onClick={() => setZoom(1)}>100%</Button>
        </div>
        <span className="ml-auto text-muted">{state === "saving" ? t("ie.saving") : state === "error" ? t("ie.saveFailed") : t("ie.saved")}</span>
      </header>

      {/* 왼쪽 도구 */}
      <aside className="flex flex-col gap-1 overflow-auto border-r border-line p-2">
        <div className="px-1 text-[10px] font-semibold text-muted">{t("ie.groupDraw")} <span className="font-normal">· {t("ie.groupDrawNote")}</span></div>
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
        {notice ? <Notice tone="warning">{t(notice)}</Notice> : null}
        {base.failed ? <Notice tone="error">{t("error.image_op_outside", { index: base.failed.index + 1, kind: base.failed.kind })}</Notice> : null}
        {locked && partialCount ? <Notice tone="error">{t("ie.lockedExisting", { count: partialCount, venue: venueName ?? "" })}</Notice> : null}
        <div ref={stageBox} className="min-h-0 flex-1 overflow-auto bg-[repeating-conic-gradient(#2a2f36_0%_25%,#22262c_0%_50%)] bg-[length:16px_16px] p-5">
          {shown ? (
            <div className="mx-auto w-fit shadow-lg">
              <Stage image={shown} zoom={zoom} layers={spec.layers} calibration={spec.calibration} selectedId={selectedId} tool={tool} cloneSource={cloneSource}
                onSelect={setSelectedId} onLayer={(l, final) => (final ? history.settle() : updateLayer(l, false))} onDrawn={onDrawn} onClick={onClick} />
            </div>
          ) : null}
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

        {selected ? (
          <Section title={t("ie.selected")} right={<button type="button" className="text-[11px] text-err hover:underline" onClick={() => removeLayer(selected.id)}>{t("common.delete")}</button>}>
            {selected.kind === "text" ? (
              <>
                <textarea className="min-h-[48px] rounded border border-line bg-panel-2 p-1 text-[12px]" value={selected.text} maxLength={500}
                  onChange={(e) => e.target.value && updateLayer({ ...selected, text: e.target.value }, false)} onBlur={history.settle} />
                <Slider label={t("ie.size")} value={Math.round(selected.size)} min={4} max={Math.max(200, Math.round(unit / 3))} onLive={(v) => updateLayer({ ...selected, size: v }, false)} onDone={history.settle} />
                <Toggle label={t("ie.bold")} checked={selected.bold} onChange={(v) => updateLayer({ ...selected, bold: v })} />
              </>
            ) : null}
            {selected.kind === "line" || selected.kind === "arrow" ? (
              <>
                <Slider label={t("ie.width")} value={Math.round(selected.width)} min={1} max={Math.max(40, Math.round(unit / 20))} onLive={(v) => updateLayer({ ...selected, width: v }, false)} onDone={history.settle} />
                {selected.kind === "arrow" ? <Slider label={t("ie.head")} value={Math.round(selected.head)} min={0} max={Math.max(120, Math.round(unit / 5))} onLive={(v) => updateLayer({ ...selected, head: v }, false)} onDone={history.settle} /> : null}
              </>
            ) : null}
            {selected.kind === "rect" || selected.kind === "ellipse" ? (
              <>
                <Slider label={t("ie.width")} value={Math.round(selected.width)} min={0} max={Math.max(40, Math.round(unit / 20))} onLive={(v) => updateLayer({ ...selected, width: v }, false)} onDone={history.settle} />
                <span className="text-[11px] text-muted">{t("ie.fill")}</span>
                <ColorRow allowNone value={selected.fill} onChange={(c) => updateLayer({ ...selected, fill: c })} />
              </>
            ) : null}
            {selected.kind === "scale_bar" ? (
              <>
                <label className="flex items-center gap-1 text-[11px]"><span className="w-14 text-muted">{t("ie.length")}</span>
                  <TextInput type="number" min={0} step="any" defaultValue={selected.length} key={selected.id + selected.length}
                    onBlur={(e) => Number(e.target.value) > 0 && updateLayer({ ...selected, length: Number(e.target.value) })} />
                  <span>{spec.calibration?.unit}</span>
                </label>
                <Slider label={t("ie.thickness")} value={Math.round(selected.thickness)} min={1} max={Math.max(60, Math.round(unit / 10))} onLive={(v) => updateLayer({ ...selected, thickness: v }, false)} onDone={history.settle} />
                <Slider label={t("ie.size")} value={Math.round(selected.label_size)} min={4} max={Math.max(200, Math.round(unit / 3))} onLive={(v) => updateLayer({ ...selected, label_size: v }, false)} onDone={history.settle} />
                <Toggle label={t("ie.showLabel")} checked={selected.show_label} onChange={(v) => updateLayer({ ...selected, show_label: v })} />
              </>
            ) : null}
            <span className="text-[11px] text-muted">{t("ie.color")}</span>
            <ColorRow value={selected.color} onChange={(c) => c && updateLayer({ ...selected, color: c })} />
            <Slider label={t("ie.opacity")} value={Math.round(selected.opacity * 100)} min={0} max={100} onLive={(v) => updateLayer({ ...selected, opacity: v / 100 }, false)} onDone={history.settle} />
          </Section>
        ) : null}

        <Section title={t("ie.layers")}>
          {spec.layers.length === 0 ? <p className="text-[11px] text-muted">{t("ie.noLayers")}</p> : null}
          {[...spec.layers].reverse().map((l) => {
            const i = spec.layers.indexOf(l);
            const swap = (j: number) => {
              const layers = [...spec.layers];
              [layers[i], layers[j]] = [layers[j], layers[i]];
              commit({ layers });
            };
            return (
              <div key={l.id} className={`flex items-center gap-1 rounded px-1 py-0.5 ${l.id === selectedId ? "bg-accent/15" : "hover:bg-panel-2"}`}>
                <input type="checkbox" aria-label={t("ie.visible")} checked={l.visible} onChange={(e) => updateLayer({ ...l, visible: e.target.checked })} />
                <button type="button" className="min-w-0 flex-1 truncate text-left" onClick={() => { setSelectedId(l.id); setTool("select"); }}>{layerName(l, i)}</button>
                <button type="button" aria-label={t("ie.up")} disabled={i === spec.layers.length - 1} className="text-muted disabled:opacity-30" onClick={() => swap(i + 1)}>▲</button>
                <button type="button" aria-label={t("ie.down")} disabled={i === 0} className="text-muted disabled:opacity-30" onClick={() => swap(i - 1)}>▼</button>
              </div>
            );
          })}
        </Section>

        <Section title={t("ie.adjust")} right={<button type="button" className="text-[11px] text-muted hover:underline" onClick={() => commit({ adjust: { ...NEUTRAL } })}>{t("ie.reset")}</button>}>
          <Slider label={t("ie.brightness")} value={spec.adjust.brightness} min={-100} max={100} onLive={(v) => live({ adjust: { ...spec.adjust, brightness: v } })} onDone={history.settle} />
          <Slider label={t("ie.contrast")} value={spec.adjust.contrast} min={-100} max={100} onLive={(v) => live({ adjust: { ...spec.adjust, contrast: v } })} onDone={history.settle} />
          <Slider label={t("ie.gamma")} value={spec.adjust.gamma} min={0.2} max={5} step={0.05} onLive={(v) => live({ adjust: { ...spec.adjust, gamma: v } })} onDone={history.settle} />
          <Toggle label={t("ie.grayscale")} checked={spec.adjust.grayscale} onChange={(v) => commit({ adjust: { ...spec.adjust, grayscale: v } })} />
          <div className="flex flex-wrap gap-1">
            <Button onClick={() => addGeometry({ kind: "rotate", turns: 3 })}>{t("ie.rotateLeft")}</Button>
            <Button onClick={() => addGeometry({ kind: "rotate", turns: 1 })}>{t("ie.rotateRight")}</Button>
            <Button onClick={() => addGeometry({ kind: "flip", axis: "h" })}>{t("ie.flipH")}</Button>
            <Button onClick={() => addGeometry({ kind: "flip", axis: "v" })}>{t("ie.flipV")}</Button>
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
          {spec.ops.some((o) => o.kind === "crop") ? <p className="text-[11px] text-muted">{t("ie.opsNote")}</p> : null}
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

export { DRAG_TOOLS };
