"use client";

import { useState } from "react";
import { ConfirmDialog, PromptDialog } from "@/components/Dialog";
import { Badge, Button, Field, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { presets as presetApi } from "@/lib/api/endpoints";
import type { Dataset, DisplayPresetData, Preset, SceneView } from "@/lib/api/types";
import { useAsync } from "@/lib/useAsync";
import { applyPlan, STYLES } from "../assistant/applyPlan";
import { findObject, updateObject } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { VIEW_PRESETS } from "../viewport/cameraViews";
import { presetActions, type VisualizationPreset } from "./builtin";

const VISUAL: VisualizationPreset[] = ["velocity", "pressure", "temperature", "streamlines", "volume"];

/** 프리셋: 시각화 · 스타일 · 카메라 · 내 프리셋. */
export function PresetsPanel({ datasets }: { datasets: Dataset[] }) {
  const { t, tError } = useI18n();
  const scene = useEditor((s) => s.scene);
  const selectedId = useEditor((s) => s.selectedId);
  const edit = useEditor((s) => s.edit);
  const send = useEditor((s) => s.send);
  const select = useEditor((s) => s.select);
  const mine = useAsync(() => presetApi.list(), []);
  const [error, setError] = useState<unknown>(null);
  const [naming, setNaming] = useState<"display" | "style" | null>(null);
  const [deleting, setDeleting] = useState<Preset | null>(null);
  const selected = findObject(scene, selectedId) ?? null;
  const ready = datasets.filter((d) => d.status === "ready" && d.meta);
  const [chosen, setChosen] = useState<number | null>(null);
  const datasetId = selected?.data?.dataset_id ?? chosen ?? ready[0]?.id ?? null;
  const dataset = ready.find((d) => d.id === datasetId);

  const applyVisual = (preset: VisualizationPreset) => {
    if (!dataset) return;
    const { actions } = presetActions(preset, dataset, scene, selected);
    const result = applyPlan(scene, actions, datasets, (kind, file) => `${t(`analysis.${kind}` as MessageKey)} · ${file}`);
    edit(() => result.scene);
    if (result.added.length) select(result.added[0]);
  };
  const setView = (view: Partial<SceneView>) => edit((s) => ({ ...s, view: { ...s.view, ...view } }));
  const applyDisplay = (data: DisplayPresetData) => {
    if (!selected?.data) return;
    edit((s) =>
      updateObject(s, selected.id, {
        opacity: data.opacity,
        wireframe: data.wireframe,
        material: data.material,
        data: { ...selected.data!, color_map: data.color_map, point_size: data.point_size, line_width: data.line_width, glyph_scale: data.glyph_scale },
      }),
    );
  };
  const save = async (kind: "display" | "style", name: string) => {
    setError(null);
    try {
      if (kind === "display" && selected?.data) {
        const d = selected.data;
        await presetApi.save("display", name, {
          color_map: d.color_map, point_size: d.point_size, line_width: d.line_width, glyph_scale: d.glyph_scale,
          opacity: selected.opacity, wireframe: selected.wireframe, material: selected.material,
        });
      } else if (kind === "style") {
        await presetApi.save("style", name, { view: scene.view });
      }
      await mine.reload();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="flex flex-col gap-3 p-2 text-[12px]">
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      <section className="flex flex-col gap-1">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("presets.visualization")}</h3>
        {!selected?.data && ready.length > 1 ? (
          <Field label={t("inspector.dataset")}>
            <Select value={String(datasetId ?? "")} onChange={(e) => setChosen(Number(e.target.value))}>
              {ready.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.filename}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        {dataset ? <div className="text-[11px] text-muted">{t("presets.target", { file: dataset.filename })}</div> : <p className="text-muted">{t("data.empty")}</p>}
        <div className="flex flex-wrap gap-1">
          {VISUAL.map((preset) => {
            const problem = dataset ? presetActions(preset, dataset, scene, selected).problem : "presets.problem.noData";
            return (
              <Button key={preset} disabled={Boolean(problem)} title={problem ? t(problem as MessageKey) : undefined} onClick={() => applyVisual(preset)}>
                {t(`presets.visual.${preset}` as MessageKey)}
              </Button>
            );
          })}
          <span className="inline-flex items-center gap-1 rounded border border-line px-2 text-[11px] text-muted/60" title={t("nav.notAvailable")}>
            {t("node.type.particle_tracing")} <Badge>{t("nav.phase", { phase: 4 })}</Badge>
          </span>
        </div>
        <p className="text-[11px] text-muted">{t("presets.matchNote")}</p>
      </section>

      <section className="flex flex-col gap-1">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("presets.style")}</h3>
        <div className="flex flex-wrap gap-1">
          {(Object.keys(STYLES) as (keyof typeof STYLES)[]).map((name) => (
            <Button key={name} onClick={() => setView(STYLES[name])}>
              {t(`presets.style.${name}` as MessageKey)}
            </Button>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-1">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("presets.camera")}</h3>
        <div className="flex flex-wrap gap-1">
          {VIEW_PRESETS.map((preset) => (
            <Button key={preset} onClick={() => send({ kind: "preset", preset })}>
              {t(`viewport.${preset}` as MessageKey)}
            </Button>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-1">
        <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("presets.mine")}</h3>
        <div className="flex flex-wrap gap-1">
          <Button disabled={!selected?.data} onClick={() => setNaming("display")}>
            {t("presets.saveDisplay")}
          </Button>
          <Button onClick={() => setNaming("style")}>{t("presets.saveStyle")}</Button>
        </div>
        {(mine.data ?? []).length === 0 ? <p className="text-[11px] text-muted">{t("presets.none")}</p> : null}
        <ul className="divide-y divide-line">
          {(mine.data ?? []).map((preset) => (
            <li key={preset.id} className="flex items-center gap-1 py-1">
              <Badge>{t(`presets.kind.${preset.kind}` as MessageKey)}</Badge>
              <span className="min-w-0 flex-1 truncate">{preset.name}</span>
              {preset.kind === "display" ? (
                <Button disabled={!selected?.data} onClick={() => applyDisplay(preset.data as unknown as DisplayPresetData)}>
                  {t("common.apply")}
                </Button>
              ) : null}
              {preset.kind === "style" ? <Button onClick={() => setView((preset.data as { view: SceneView }).view)}>{t("common.apply")}</Button> : null}
              {preset.kind === "graph" ? <span className="text-[11px] text-muted">{t("presets.graphHint")}</span> : null}
              <Button variant="ghost" onClick={() => setDeleting(preset)} aria-label={t("common.delete")}>
                ✕
              </Button>
            </li>
          ))}
        </ul>
      </section>

      {naming ? (
        <PromptDialog
          title={naming === "display" ? t("presets.saveDisplay") : t("presets.saveStyle")}
          confirmLabel={t("common.save")}
          onClose={() => setNaming(null)}
          onConfirm={(name) => {
            const kind = naming;
            setNaming(null);
            void save(kind, name);
          }}
        />
      ) : null}
      {deleting ? (
        <ConfirmDialog
          danger
          message={t("presets.confirmDelete", { name: deleting.name })}
          confirmLabel={t("common.delete")}
          onClose={() => setDeleting(null)}
          onConfirm={() => {
            const target = deleting;
            setDeleting(null);
            void presetApi.remove(target.id).then(() => mine.reload(), setError);
          }}
        />
      ) : null}
    </div>
  );
}
