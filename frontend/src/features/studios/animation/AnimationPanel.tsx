"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Badge, Button, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Dataset, Look, SceneObject, Series, Vec3 } from "@/lib/api/types";
import { addCameraKey, removeCameraKey } from "@/features/editor/animation/keys";
import { RenderDialog } from "@/features/editor/animation/RenderDialog";
import { ChiralitySection } from "@/features/editor/chirality/ChiralitySection";
import { ChiralStructureSection } from "@/features/editor/chirality/structures/ChiralStructureSection";
import { AppearanceSection, GeometrySection, LightSection, TransformSection } from "@/features/editor/inspector/sections";
import { NumberField } from "@/features/editor/inspector/NumberField";
import { MoleculeSection } from "@/features/editor/molecules/MoleculeSection";
import { findObject, updateObject } from "@/features/editor/state/sceneOps";
import { useEditor } from "@/features/editor/state/store";
import { centerDistance, MAX_DURATION, rescaleAnimation, SPEEDS } from "./motion";
import { AiCinematic } from "@/features/storyboard/AiCinematic";
import { PhotoMeasure } from "./PhotoMeasure";
import { ModelDiagram } from "./ModelDiagram";
import { SpinPanel } from "./SpinPanel";
import { TubeFields } from "@/features/studios/shots/TubeFields";

const LOOKS: Look[] = ["scientific", "studio", "bright", "cinematic", "doc_ink", "doc_slate", "doc_ivory", "doc_paper"];
const lookKey = (l: Look) => `render.look${l.split("_").map((w) => w[0].toUpperCase() + w.slice(1)).join("")}`;

function Group({ n, title, hint, children, open = true }: { n: number; title: string; hint?: string; children: ReactNode; open?: boolean }) {
  return (
    <details open={open} className="border-b border-line">
      <summary className="flex cursor-pointer items-baseline gap-2 px-2 py-1.5 text-[12px] font-semibold">
        <span className="num text-muted">{n}</span>
        {title}
        {hint ? <span className="truncate text-[10px] font-normal text-muted">{hint}</span> : null}
      </summary>
      <div className="flex flex-col gap-1 pb-2">{children}</div>
    </details>
  );
}

/**
 * 3D 애니메이션 스튜디오의 제작 칸: 지시서 순서대로 ① 구조 ② 재질 · 색 · 표면 ③ 회전 · 이동 ④ 거리 재기
 * ⑤ 조명 · 연출 틀 ⑥ 카메라 ⑦ 모션 속도 ⑧ 렌더 품질. 구조 값에는 출처(논문 · 그림에서 잼 · 가정)가 붙어 있다.
 */
export function AnimationPanel({ projectId, datasets, series, flush, onDatasetCreated }: {
  projectId: number;
  datasets: Dataset[];
  series: Series[];
  flush: () => Promise<boolean>;
  onDatasetCreated: (id: number, position: Vec3 | null) => void;
}) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const selectedId = useEditor((s) => s.selectedId);
  const select = useEditor((s) => s.select);
  const edit = useEditor((s) => s.edit);
  const time = useEditor((s) => s.timeline.time);
  const setTimeline = useEditor((s) => s.setTimeline);
  const [other, setOther] = useState<string>("");
  const [rendering, setRendering] = useState(false);
  const [spinOpen, setSpinOpen] = useState(false);
  void series;

  const object = findObject(scene, selectedId);
  const patchOf = (id: string) => (p: Partial<SceneObject>) => edit((s) => updateObject(s, id, p));
  const dataset = object?.data ? datasets.find((d) => d.id === object.data!.dataset_id) : undefined;
  const kind = dataset?.display?.kind;
  const anim = scene.animation;
  const setAnim = (change: (a: typeof anim) => typeof anim) => edit((s) => ({ ...s, animation: change(s.animation) }));
  const lights = scene.objects.filter((o) => o.type === "light");
  const solids = scene.objects.filter((o) => o.type !== "light" && o.type !== "group");
  const target = solids.find((o) => o.id === other) ?? null;
  const sourced = object?.shape?.kind === "chiral" ? Object.keys(object.shape.sources ?? {}).length : 0;

  // 고른 물체가 없으면 첫 물체를 저절로 고른다(위 목록을 찾지 않아도 바로 고칠 수 있게)
  useEffect(() => {
    if (!object && solids.length) select(solids[0].id);
  }, [object, solids.length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="text-[12px]">
      <div className="flex flex-col gap-1 border-b border-line bg-panel-2 px-2 py-2">
        <span className="text-[11px] font-semibold">{t("anim.pickTitle")}</span>
        {solids.length === 0 ? <span className="text-[11px] text-muted">{t("anim.noObjects")}</span> : null}
        <div className="flex flex-wrap gap-1">
          {solids.map((o) => (
            <Button key={o.id} variant={o.id === selectedId ? "primary" : "default"} onClick={() => select(o.id)}>
              {o.id === selectedId ? "✓ " : ""}{o.name}
            </Button>
          ))}
        </div>
      </div>

      <details open={spinOpen} onToggle={(e) => setSpinOpen((e.currentTarget as HTMLDetailsElement).open)} className="border-b border-line">
        <summary className="flex cursor-pointer items-baseline gap-2 px-2 py-1.5 text-[12px] font-semibold">
          <span className="num text-muted">↻</span>
          {t("spin.title")}
          <span className="truncate text-[10px] font-normal text-muted">{t("spin.hint")}</span>
        </summary>
        <div className="pb-2">
          {spinOpen && object && object.type !== "light" ? <SpinPanel object={object} /> : <p className="px-2 text-muted">{t("anim.pickObject")}</p>}
        </div>
      </details>

      <Group n={1} title={t("anim.structure")} hint={t("anim.structureHint")}>
        {!object ? <p className="px-2 text-muted">{t("anim.pickObject")}</p> : null}
        {object?.shape?.kind === "chiral" ? (
          <>
            <div className="px-2">
              <Badge tone={sourced ? "ok" : "warn"}>{sourced ? t("anim.sourced", { count: sourced }) : t("anim.noSources")}</Badge>
            </div>
            {object.shape.chiral ? <ModelDiagram structure={object.shape.chiral} /> : null}
            <ChiralStructureSection object={object} patch={patchOf(object.id)} />
            <PhotoMeasure object={object} patch={patchOf(object.id)} />
          </>
        ) : null}
        {object && kind === "molecule" && dataset ? <MoleculeSection object={object} dataset={dataset} onCreated={onDatasetCreated} /> : null}
        {object?.type === "geometry" && object.shape?.kind === "tube" ? <TubeFields object={object} patch={patchOf(object.id)} /> : null}
        {object?.type === "geometry" && object.shape?.kind !== "chiral" && object.shape?.kind !== "tube" ? <GeometrySection object={object} patch={patchOf(object.id)} /> : null}
        {object ? <ChiralitySection object={object} /> : null}
      </Group>

      <Group n={2} title={t("anim.material")} hint={t("anim.materialHint")}>
        {object && object.type !== "light" ? (
          <AppearanceSection object={object} patch={patchOf(object.id)} isPoints={kind === "molecule" || String(kind) === "points"} colorless={kind === "molecule"} />
        ) : (
          <p className="px-2 text-muted">{t("anim.pickObject")}</p>
        )}
      </Group>

      <Group n={3} title={t("anim.transform")} open={false}>
        {object ? <TransformSection object={object} patch={patchOf(object.id)} extent={1000} /> : <p className="px-2 text-muted">{t("anim.pickObject")}</p>}
      </Group>

      <Group n={4} title={t("anim.distance")} hint={t("anim.distanceHint")} open={false}>
        <div className="flex flex-col gap-1 px-2">
          <Select value={other} onChange={(e) => setOther(e.target.value)}>
            <option value="">{t("anim.distanceTo")}</option>
            {solids.filter((o) => o.id !== selectedId).map((o) => (
              <option key={o.id} value={o.id}>{o.name}</option>
            ))}
          </Select>
          {object && target ? (
            <span className="num">
              {t("anim.distanceValue", { a: object.name, b: target.name, d: centerDistance(object.transform.position, target.transform.position).toFixed(2) })}
            </span>
          ) : null}
        </div>
      </Group>

      <Group n={5} title={t("anim.lighting")} hint={t("anim.lightingHint")} open={false}>
        <label className="flex items-center gap-1 px-2">
          <span className="text-muted">{t("render.look")}</span>
          <Select value={scene.view.look ?? "scientific"} onChange={(e) => edit((s) => ({ ...s, view: { ...s.view, look: e.target.value as Look } }))}>
            {LOOKS.map((l) => (
              <option key={l} value={l}>{t(lookKey(l) as never)}</option>
            ))}
          </Select>
        </label>
        {lights.map((l) => (
          <div key={l.id} className="border-t border-line pt-1">
            <div className="px-2 text-muted">{l.name}</div>
            <LightSection object={l} patch={patchOf(l.id)} />
          </div>
        ))}
      </Group>

      <Group n={6} title={t("anim.camera")} hint={t("anim.cameraHint", { count: anim.camera.length })} open={false}>
        <div className="flex flex-col gap-1 px-2">
          <Button disabled={!scene.camera} onClick={() => scene.camera && setAnim((a) => addCameraKey(a, { time, ...scene.camera! }))}>
            {t("anim.cameraAdd", { time: time.toFixed(2) })}
          </Button>
          {anim.camera.map((k) => (
            <div key={k.time} className="flex items-center gap-1">
              <button type="button" className="num text-accent hover:underline" onClick={() => setTimeline({ time: k.time, preview: true })}>{k.time.toFixed(2)} s</button>
              <button type="button" className="ml-auto text-[11px] text-muted hover:text-err" onClick={() => setAnim((a) => removeCameraKey(a, k.time))}>{t("timeline.captionRemove")}</button>
            </div>
          ))}
        </div>
      </Group>

      <Group n={7} title={t("anim.motion")} hint={t("anim.motionHint", { seconds: anim.duration.toFixed(1) })} open={false}>
        <div className="flex flex-col gap-1 px-2">
          <div className="flex flex-wrap gap-1">
            {SPEEDS.map((f) => (
              <Button key={f} disabled={anim.duration * f > MAX_DURATION || anim.duration * f < 0.5} onClick={() => setAnim((a) => rescaleAnimation(a, f))}>
                {f < 1 ? t("anim.faster", { f: (1 / f).toFixed(2).replace(/\.?0+$/, "") }) : t("anim.slower", { f: String(f) })}
              </Button>
            ))}
          </div>
          <p className="text-[11px] text-muted">{t("anim.motionNote")}</p>
          <NumberField label={t("timeline.fps")} value={anim.fps} min={1} max={120} step={1} check={(v) => (v < 1 || v > 120 ? "inspector.invalidNumber" : null)} onCommit={(fps) => setAnim((a) => ({ ...a, fps: Math.round(fps) }))} />
        </div>
      </Group>

      <Group n={8} title={t("anim.quality")} hint={t("anim.qualityHint")} open={false}>
        <div className="flex flex-col gap-1 px-2">
          <p className="text-[11px] text-muted">{t("anim.qualityNote")}</p>
          <Button variant="primary" onClick={() => setRendering(true)}>{t("render.open")}</Button>
        </div>
      </Group>
      <Group n={9} title={t("anim.aiVideo")} hint={t("anim.aiVideoHint")} open={false}>
        <div className="px-2">
          <AiCinematic projectId={projectId} storyboard={null} />
        </div>
      </Group>
      {rendering ? <RenderDialog projectId={projectId} time={time} flush={flush} onClose={() => setRendering(false)} /> : null}
    </div>
  );
}
