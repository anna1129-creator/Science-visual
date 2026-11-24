"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type MouseEvent } from "react";
import { Badge, Button, Field, Notice, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { figures as figureApi, renders as renderApi } from "@/lib/api/endpoints";
import type { Annotation, FigureAsset, FigureInfo, FigurePanel, FigurePreview, FigureSpec, LegendItem, Render } from "@/lib/api/types";
import { annotation, fitPanels, toPanel } from "./figureSpec";

const SAVE_MS = 600;
type Placing = { kind: Annotation["kind"]; first: { x: number; y: number } | null } | null;

function num(text: string, fallback: number): number {
  const v = Number(text);
  return Number.isFinite(v) ? v : fallback;
}

/** 논문 그림 편집: 크기 · 칸 · 글자 · 범례, 패널(렌더 · 이미지) · 색 막대 · 축척 막대 · 표시, 내보내기. */
export function FigureEditor({ figureId }: { figureId: number }) {
  const { t, tCode, tError } = useI18n();
  const [figure, setFigure] = useState<FigureInfo | null>(null);
  const [name, setName] = useState("");
  const [spec, setSpec] = useState<FigureSpec | null>(null);
  const [stills, setStills] = useState<Render[]>([]);
  const [assets, setAssets] = useState<FigureAsset[]>([]);
  const [preview, setPreview] = useState<FigurePreview | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [placing, setPlacing] = useState<Placing>(null);
  const [state, setState] = useState<"saved" | "saving" | "error">("saved");
  const [error, setError] = useState<unknown>(null);
  const dirty = useRef(false);
  const uploadRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    void (async () => {
      try {
        const f = await figureApi.get(figureId);
        setFigure(f);
        setName(f.name);
        setSpec(f.spec.panels.length ? f.spec : (fitPanels(f.spec, f.spec.rows, f.spec.cols) ?? f.spec));
        setSelected(f.spec.panels[0]?.id ?? "p1");
        const [renders, files] = await Promise.all([renderApi.list(f.project_id), figureApi.assets(f.project_id)]);
        setStills(renders.filter((r) => r.status === "ready" && r.settings.still));
        setAssets(files);
        setPreview(await figureApi.preview(figureId));
      } catch (e) {
        setError(e);
      }
    })();
  }, [figureId]);

  const change = useCallback((next: FigureSpec) => {
    dirty.current = true;
    setSpec(next);
  }, []);

  useEffect(() => {
    if (!spec || !dirty.current) return;
    setState("saving");
    const timer = window.setTimeout(async () => {
      try {
        await figureApi.save(figureId, name.trim() || "Figure", spec);
        dirty.current = false;
        setPreview(await figureApi.preview(figureId));
        setState("saved");
        setError(null);
      } catch (e) {
        setState("error");
        setError(e);
      }
    }, SAVE_MS);
    return () => window.clearTimeout(timer);
  }, [spec, name, figureId]);

  if (!spec || !figure) return <div className="p-4 text-muted">{error ? tError(error) : t("common.loading")}</div>;
  const panel = spec.panels.find((p) => p.id === selected) ?? null;
  const setPanel = (patch: Partial<FigurePanel>) => panel && change({ ...spec, panels: spec.panels.map((p) => (p.id === panel.id ? { ...p, ...patch } : p)) });
  const render = panel?.source.kind === "render" ? stills.find((r) => r.id === panel.source.render_id) : undefined;
  const colorbars = render?.report?.colorbars ?? [];

  const click = (e: MouseEvent<HTMLDivElement>) => {
    if (!preview) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const fx = (e.clientX - rect.left) / rect.width;
    const fy = (e.clientY - rect.top) / rect.height;
    const hit = preview.panels.find((p) => toPanel(p.box, fx, fy));
    if (!hit) return;
    if (!placing || hit.id !== selected) {
      setSelected(hit.id);
      return;
    }
    const at = toPanel(hit.box, fx, fy)!;
    const target = spec.panels.find((p) => p.id === hit.id)!;
    if ((placing.kind === "arrow" || placing.kind === "measure") && !placing.first) {
      setPlacing({ ...placing, first: at });
      return;
    }
    const note = placing.first ? annotation(placing.kind, placing.first.x, placing.first.y, at) : annotation(placing.kind, at.x, at.y);
    if (placing.kind === "text" || placing.kind === "label") note.text = t("figure.newText");
    change({ ...spec, panels: spec.panels.map((p) => (p.id === target.id ? { ...p, annotations: [...p.annotations, note] } : p)) });
    setPlacing(null);
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    try {
      const asset = await figureApi.upload(figure.project_id, file);
      setAssets((a) => [...a, asset]);
      setPanel({ source: { kind: "image", render_id: null, asset_id: asset.id, pixel_size: null, unit: null } });
    } catch (e) {
      setError(e);
    }
  };
  const setLegend = (legend: LegendItem[]) => change({ ...spec, legend });
  const regrid = (rows: number, cols: number) => {
    const next = fitPanels(spec, rows, cols);
    if (next) change(next);
    else setError(new Error(t("figure.cannotShrink")));
  };

  return (
    <div className="grid h-full min-h-[640px] grid-cols-1 gap-0 lg:grid-cols-[250px_minmax(0,1fr)_320px]">
      <aside className="flex flex-col gap-2 overflow-auto border-r border-line p-3 text-[12px]">
        <Link href="/figure" className="text-[11px] text-accent hover:underline">
          ← {t("nav.figure")}
        </Link>
        <Field label={t("common.name")}>
          <TextInput value={name} maxLength={120} onChange={(e) => ((dirty.current = true), setName(e.target.value))} />
        </Field>
        <div className="grid grid-cols-2 gap-1">
          <Field label={t("figure.width")}>
            <TextInput type="number" min={20} max={500} value={spec.width_mm} onChange={(e) => change({ ...spec, width_mm: num(e.target.value, spec.width_mm) })} />
          </Field>
          <Field label={t("figure.height")}>
            <TextInput type="number" min={20} max={500} value={spec.height_mm} onChange={(e) => change({ ...spec, height_mm: num(e.target.value, spec.height_mm) })} />
          </Field>
          <Field label={t("figure.rows")}>
            <Select value={spec.rows} onChange={(e) => regrid(Number(e.target.value), spec.cols)}>
              {[1, 2, 3, 4].map((n) => <option key={n}>{n}</option>)}
            </Select>
          </Field>
          <Field label={t("figure.cols")}>
            <Select value={spec.cols} onChange={(e) => regrid(spec.rows, Number(e.target.value))}>
              {[1, 2, 3, 4].map((n) => <option key={n}>{n}</option>)}
            </Select>
          </Field>
          <Field label={t("figure.dpi")}>
            <TextInput type="number" min={72} max={1200} value={spec.dpi} onChange={(e) => change({ ...spec, dpi: Math.round(num(e.target.value, spec.dpi)) })} />
          </Field>
          <Field label={t("figure.font")}>
            <TextInput type="number" min={4} max={24} step={0.5} value={spec.font_pt} onChange={(e) => change({ ...spec, font_pt: num(e.target.value, spec.font_pt) })} />
          </Field>
          <Field label={t("figure.background")}>
            <input type="color" className="h-7 w-full" value={spec.background} onChange={(e) => change({ ...spec, background: e.target.value })} />
          </Field>
          <Field label={t("figure.textColor")}>
            <input type="color" className="h-7 w-full" value={spec.text_color} onChange={(e) => change({ ...spec, text_color: e.target.value })} />
          </Field>
        </div>
        <p className="text-[11px] text-muted">{t("figure.sizeHint")}</p>
        <h3 className="mt-2 text-[11px] font-semibold tracking-wide text-muted uppercase">{t("figure.legend")}</h3>
        {spec.legend.map((item, i) => (
          <div key={i} className="flex items-center gap-1">
            <input type="color" className="h-7 w-8" value={item.color} onChange={(e) => setLegend(spec.legend.map((l, j) => (j === i ? { ...l, color: e.target.value } : l)))} />
            <TextInput value={item.label} maxLength={100} onChange={(e) => setLegend(spec.legend.map((l, j) => (j === i ? { ...l, label: e.target.value || " " } : l)))} />
            <Select value={item.kind} onChange={(e) => setLegend(spec.legend.map((l, j) => (j === i ? { ...l, kind: e.target.value as LegendItem["kind"] } : l)))}>
              <option value="patch">■</option>
              <option value="line">—</option>
              <option value="marker">●</option>
            </Select>
            <Button variant="ghost" onClick={() => setLegend(spec.legend.filter((_, j) => j !== i))} aria-label={t("common.delete")}>
              ✕
            </Button>
          </div>
        ))}
        <Button disabled={spec.legend.length >= 20} onClick={() => setLegend([...spec.legend, { label: t("figure.legendItem"), color: "#4c9aff", kind: "patch" }])}>
          + {t("figure.addLegend")}
        </Button>
        <Field label={t("figure.legendPosition")}>
          <Select value={spec.legend_position} onChange={(e) => change({ ...spec, legend_position: e.target.value as FigureSpec["legend_position"] })}>
            <option value="bottom">{t("figure.pos.bottom")}</option>
            <option value="right">{t("figure.pos.right")}</option>
            <option value="none">{t("figure.pos.none")}</option>
          </Select>
        </Field>
      </aside>

      <main className="flex min-w-0 flex-col gap-2 overflow-auto bg-bg p-3">
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          <Badge tone={state === "error" ? "err" : state === "saving" ? "info" : "ok"}>{t(`figure.state.${state}` as MessageKey)}</Badge>
          <span className="text-muted">{t("figure.export")}</span>
          {(["pdf", "svg", "tiff", "png"] as const).map((fmt) => (
            <a key={fmt} className={`rounded border border-line px-2 py-0.5 ${state === "saved" ? "text-accent hover:underline" : "pointer-events-none opacity-50"}`} href={figureApi.exportUrl(figureId, fmt)} download>
              {fmt.toUpperCase()}
            </a>
          ))}
          <span className="text-[11px] text-muted">{t("figure.exportNote")}</span>
        </div>
        {placing ? <Notice tone="info">{t(placing.first ? "figure.placeEnd" : "figure.placeStart", { kind: t(`figure.kind.${placing.kind}` as MessageKey) })}</Notice> : null}
        {preview ? (
          <div className={`relative mx-auto w-full max-w-[1000px] ${placing ? "cursor-crosshair" : "cursor-pointer"}`} onClick={click}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={`data:image/png;base64,${preview.image}`} alt={name} className="block w-full border border-line" />
            {preview.panels.map((p) => (
              <div
                key={p.id}
                className={`pointer-events-none absolute border-2 ${p.id === selected ? "border-accent" : "border-transparent"}`}
                style={{ left: `${p.box[0] * 100}%`, top: `${p.box[1] * 100}%`, width: `${(p.box[2] - p.box[0]) * 100}%`, height: `${(p.box[3] - p.box[1]) * 100}%` }}
              />
            ))}
          </div>
        ) : null}
        {(preview?.warnings ?? []).map((w, i) => (
          <Notice key={i} tone="warning">
            {tCode("issue", w.code, w.params)}
          </Notice>
        ))}
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      </main>

      <aside className="flex flex-col gap-2 overflow-auto border-l border-line p-3 text-[12px]">
        {!panel ? (
          <p className="text-muted">{t("figure.selectPanel")}</p>
        ) : (
          <>
            <h3 className="text-[13px] font-semibold">
              {t("figure.panel")} {panel.label || String.fromCharCode(65 + spec.panels.indexOf(panel))}
            </h3>
            <Field label={t("figure.source")}>
              <Select
                value={panel.source.kind === "render" ? `r${panel.source.render_id}` : panel.source.kind === "image" ? `a${panel.source.asset_id}` : "empty"}
                onChange={(e) => {
                  const v = e.target.value;
                  if (v === "empty") setPanel({ source: { kind: "empty", render_id: null, asset_id: null, pixel_size: null, unit: null } });
                  else if (v.startsWith("r")) setPanel({ source: { kind: "render", render_id: Number(v.slice(1)), asset_id: null, pixel_size: null, unit: null } });
                  else setPanel({ source: { kind: "image", render_id: null, asset_id: Number(v.slice(1)), pixel_size: null, unit: null } });
                }}
              >
                <option value="empty">{t("figure.src.empty")}</option>
                {stills.map((r) => (
                  <option key={r.id} value={`r${r.id}`}>
                    {t("figure.src.render", { id: r.id, size: `${r.report?.width}×${r.report?.height}`, projection: t(`render.proj.${r.report?.projection ?? "perspective"}` as MessageKey) })}
                  </option>
                ))}
                {assets.map((a) => (
                  <option key={a.id} value={`a${a.id}`}>
                    {t("figure.src.image", { name: a.filename, size: `${a.width}×${a.height}` })}
                  </option>
                ))}
              </Select>
            </Field>
            <input ref={uploadRef} type="file" accept=".png,.jpg,.jpeg,.tif,.tiff" className="hidden" onChange={(e) => void upload(e.target.files?.[0])} />
            <Button onClick={() => uploadRef.current?.click()}>{t("figure.uploadImage")}</Button>
            {stills.length === 0 ? <p className="text-[11px] text-muted">{t("figure.noStills")}</p> : null}
            {panel.source.kind === "image" ? (
              <div className="grid grid-cols-2 gap-1">
                <Field label={t("figure.pixelSize")}>
                  <TextInput type="number" min={0} value={panel.source.pixel_size ?? ""} onChange={(e) => setPanel({ source: { ...panel.source, pixel_size: Number(e.target.value) > 0 ? Number(e.target.value) : null } })} />
                </Field>
                <Field label={t("figure.unit")}>
                  <TextInput maxLength={20} value={panel.source.unit ?? ""} onChange={(e) => setPanel({ source: { ...panel.source, unit: e.target.value || null } })} />
                </Field>
              </div>
            ) : null}
            <div className="grid grid-cols-2 gap-1">
              <Field label={t("figure.label")}>
                <TextInput maxLength={4} value={panel.label} placeholder={String.fromCharCode(65 + spec.panels.indexOf(panel))} onChange={(e) => setPanel({ label: e.target.value })} />
              </Field>
              <Field label={t("figure.title")}>
                <TextInput maxLength={200} value={panel.title} onChange={(e) => setPanel({ title: e.target.value })} />
              </Field>
              <Field label={t("figure.xLabel")}>
                <TextInput maxLength={100} value={panel.x_label} onChange={(e) => setPanel({ x_label: e.target.value })} />
              </Field>
              <Field label={t("figure.yLabel")}>
                <TextInput maxLength={100} value={panel.y_label} onChange={(e) => setPanel({ y_label: e.target.value })} />
              </Field>
            </div>

            <h4 className="mt-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{t("figure.colorbar")}</h4>
            <Toggle label={t("figure.showColorbar")} checked={panel.colorbar.show} onChange={(show) => setPanel({ colorbar: { ...panel.colorbar, show } })} />
            {panel.colorbar.show ? (
              <>
                <Select value={panel.colorbar.object_id ?? ""} onChange={(e) => setPanel({ colorbar: { ...panel.colorbar, object_id: e.target.value || null } })}>
                  <option value="">{t("figure.firstColorbar")}</option>
                  {colorbars.map((c) => (
                    <option key={c.object_id} value={c.object_id}>
                      {c.object} · {c.variable} [{c.unit ?? "—"}] {c.range[0].toPrecision(4)} – {c.range[1].toPrecision(4)}
                    </option>
                  ))}
                </Select>
                <TextInput placeholder={t("figure.autoLabel")} maxLength={120} value={panel.colorbar.label ?? ""} onChange={(e) => setPanel({ colorbar: { ...panel.colorbar, label: e.target.value || null } })} />
                <Select value={panel.colorbar.orientation} onChange={(e) => setPanel({ colorbar: { ...panel.colorbar, orientation: e.target.value as "vertical" | "horizontal" } })}>
                  <option value="vertical">{t("figure.vertical")}</option>
                  <option value="horizontal">{t("figure.horizontal")}</option>
                </Select>
                <p className="text-[11px] text-muted">{t("figure.colorbarNote")}</p>
              </>
            ) : null}

            <h4 className="mt-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{t("figure.scaleBar")}</h4>
            <Toggle label={t("figure.showScaleBar")} checked={panel.scale_bar.show} onChange={(show) => setPanel({ scale_bar: { ...panel.scale_bar, show, unit: panel.scale_bar.unit || render?.report?.length_unit || panel.source.unit || "" } })} />
            {panel.scale_bar.show ? (
              <div className="grid grid-cols-2 gap-1">
                <Field label={t("figure.length")}>
                  <TextInput type="number" min={0} value={panel.scale_bar.length} onChange={(e) => Number(e.target.value) > 0 && setPanel({ scale_bar: { ...panel.scale_bar, length: Number(e.target.value) } })} />
                </Field>
                <Field label={t("figure.unit")}>
                  <TextInput maxLength={20} value={panel.scale_bar.unit} onChange={(e) => setPanel({ scale_bar: { ...panel.scale_bar, unit: e.target.value } })} />
                </Field>
                <Field label={t("figure.position")}>
                  <Select value={panel.scale_bar.position} onChange={(e) => setPanel({ scale_bar: { ...panel.scale_bar, position: e.target.value as FigurePanel["scale_bar"]["position"] } })}>
                    {(["lower right", "lower left", "upper right", "upper left"] as const).map((p) => (
                      <option key={p} value={p}>
                        {t(`figure.corner.${p.replace(" ", "_")}` as MessageKey)}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("figure.color")}>
                  <input type="color" className="h-7 w-full" value={panel.scale_bar.color} onChange={(e) => setPanel({ scale_bar: { ...panel.scale_bar, color: e.target.value } })} />
                </Field>
              </div>
            ) : null}
            <p className="text-[11px] text-muted">{t("figure.scaleNote")}</p>

            <h4 className="mt-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{t("figure.annotations")}</h4>
            <div className="flex flex-wrap gap-1">
              {(["text", "label", "arrow", "measure"] as const).map((kind) => (
                <Button key={kind} active={placing?.kind === kind} disabled={panel.source.kind === "empty"} onClick={() => setPlacing(placing?.kind === kind ? null : { kind, first: null })}>
                  + {t(`figure.kind.${kind}` as MessageKey)}
                </Button>
              ))}
            </div>
            {panel.annotations.map((a, i) => (
              <div key={i} className="flex flex-col gap-1 rounded border border-line p-1">
                <div className="flex items-center gap-1">
                  <Badge>{t(`figure.kind.${a.kind}` as MessageKey)}</Badge>
                  <input type="color" className="h-6 w-8" value={a.color} onChange={(e) => setPanel({ annotations: panel.annotations.map((x, j) => (j === i ? { ...x, color: e.target.value } : x)) })} />
                  <TextInput value={a.text} maxLength={200} placeholder={a.kind === "measure" ? t("figure.measureAuto") : ""} onChange={(e) => setPanel({ annotations: panel.annotations.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} />
                  <Button variant="ghost" onClick={() => setPanel({ annotations: panel.annotations.filter((_, j) => j !== i) })} aria-label={t("common.delete")}>
                    ✕
                  </Button>
                </div>
              </div>
            ))}
          </>
        )}
      </aside>
    </div>
  );
}
