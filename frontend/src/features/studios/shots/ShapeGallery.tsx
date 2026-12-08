"use client";

import type { ReactNode } from "react";
import { useI18n } from "@/i18n/I18nProvider";
import type { ChiralModel, SceneObject, ShapeKind } from "@/lib/api/types";
import { applyPreset, lookFor, modelInfo, useChiralCatalog } from "@/features/editor/chirality/structures/catalog";
import { chiralObject, geometryObject } from "@/features/editor/state/defaults";
import { addObject } from "@/features/editor/state/sceneOps";
import { useEditor } from "@/features/editor/state/store";
import { sphereOfBounds } from "@/features/editor/viewport/cameraViews";
import { useViewport } from "@/features/editor/viewport/viewportStore";
import { applyShots, newShot, type ShotPlan } from "./shotCamera";
import { ImageTo3D } from "./ImageTo3D";
import { useDraw } from "./drawStore";
import { PhotoModel } from "./PhotoModel";
import { useStart } from "./startStore";

const stroke = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };

/** 모형마다 한눈에 알아볼 수 있는 작은 그림(모양을 정확히 그리는 게 아니라 구별용). */
const ICON: Record<string, ReactNode> = {
  helicoid: (<g {...stroke}><rect x="10" y="10" width="44" height="44" rx="6" /><path d="M32 12 L28 30 L12 34 M52 30 L34 34 L30 52 M32 12 Q40 22 34 34" /></g>),
  nanocrystal: (<g {...stroke}><path d="M32 8 L54 32 L32 56 L10 32 Z M10 32 L32 40 L54 32 M32 8 L32 40 M32 40 L32 56" /></g>),
  particle_helix: (<g>{[0, 1, 2, 3, 4, 5, 6, 7].map((i) => <circle key={i} cx={32 + 16 * Math.sin(i * 0.9)} cy={8 + i * 6.5} r={4.5} fill="currentColor" opacity={0.55 + 0.45 * Math.cos(i * 0.9) ** 2} />)}</g>),
  rod_stack: (<g {...stroke}>{[0, 1, 2, 3].map((i) => <line key={i} x1={14 + i * 3} y1={16 + i * 10} x2={50 - i * 3} y2={12 + i * 12} strokeWidth={5} />)}</g>),
  gammadion: (<g {...stroke} strokeWidth={5}><path d="M32 12 V32 H52 M32 32 V52 H12 M32 32 H12 V20 M32 32 H52 V44" /></g>),
  helix_array: (<g {...stroke}>{[14, 32, 50].map((x) => <path key={x} d={`M${x} 8 q8 6 0 12 q-8 6 0 12 q8 6 0 12 q-8 6 0 12`} />)}</g>),
  ciss_device: (<g {...stroke}><rect x="8" y="40" width="48" height="10" rx="2" /><path d="M24 40 q8 -6 0 -12 q-8 -6 0 -12 q8 -6 0 -10 M40 40 q8 -6 0 -12 q-8 -6 0 -12 q8 -6 0 -10" /></g>),
  cpl_beam: (<g {...stroke}><path d="M8 32 H56" strokeDasharray="3 4" /><path d="M14 32 q6 -14 12 0 q6 14 12 0 q6 -14 12 0" /></g>),
  sphere: (<g {...stroke}><circle cx="32" cy="32" r="20" /><ellipse cx="32" cy="32" rx="20" ry="7" opacity={0.5} /></g>),
  box: (<g {...stroke}><path d="M14 22 L32 12 L50 22 L50 44 L32 54 L14 44 Z M14 22 L32 32 L50 22 M32 32 V54" /></g>),
  plane: (<g {...stroke}><path d="M8 40 L28 26 L56 26 L36 40 Z" /></g>),
  helix: (<g {...stroke}><path d="M22 8 q20 6 0 12 q-20 6 0 12 q20 6 0 12 q-20 6 0 12" /></g>),
};
const BASIC: ShapeKind[] = ["sphere", "box", "plane", "helix"];

function Card({ icon, label, note, onClick }: { icon: ReactNode; label: string; note?: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="flex flex-col items-center gap-1 rounded border border-line p-2 text-center hover:border-accent hover:bg-panel-2">
      <svg viewBox="0 0 64 64" className="h-12 w-12 text-accent" aria-hidden>{icon}</svg>
      <span className="text-[11px] font-medium leading-tight">{label}</span>
      {note ? <span className="text-[10px] leading-tight text-muted">{note}</span> : null}
    </button>
  );
}

/**
 * 도형 모음: 눌러서 장면에 넣는다. 카이럴 모형은 실제 크기(nm) 기본값, 논문 견본은 값마다 출처가 붙는다.
 * 장면 목록이 비어 있으면 넣은 도형으로 첫 장면(크기를 넘나드는 줌인)을 만들어 바로 미리 볼 수 있게 한다.
 */
export function ShapeGallery({ projectId, onOpenData, onDatasetCreated }: { projectId: number; onOpenData: () => void; onDatasetCreated: (id: number) => void }) {
  const { t, tCode } = useI18n();
  const { catalog } = useChiralCatalog();
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  const send = useEditor((s) => s.send);
  const bounds = useViewport((s) => s.bounds);
  const drawing = useDraw((s) => s.drawing);
  const photoOpen = useStart((s) => s.photoOpen);
  const setDrawing = useDraw((s) => s.setDrawing);

  const place = (obj: SceneObject) => {
    edit((s) => {
      const next = addObject(s, obj, null);
      const shots = (next.animation.shots ?? []) as ShotPlan[];
      if (shots.length) return next;
      const whole = bounds ? sphereOfBounds(bounds) : { center: [0, 0, 0] as [number, number, number], radius: 10 };
      return { ...next, animation: applyShots(next.animation, [newShot(obj.id, obj.name, 0)], next, whole) };
    });
    select(obj.id);
    send({ kind: "fit" });
  };
  const addModel = (model: ChiralModel) => {
    const info = modelInfo(catalog, model);
    if (info) place(chiralObject({ ...info.defaults }, {}, lookFor(info.defaults), tCode("chiral.model", model)));
  };

  return (
    <div className="flex flex-col gap-2 overflow-auto p-2 text-[12px]">
      <p className="text-[11px] text-muted">{t("shapes.about")}</p>
      <details open={photoOpen} className="rounded border border-line p-1.5">
        <summary className="cursor-pointer font-semibold">{t("photoModel.title")}</summary>
        <div className="mt-1">
          <PhotoModel projectId={projectId} onCreate={place} />
        </div>
      </details>
      <div className="font-semibold">{t("shapes.models")}</div>
      <div className="grid grid-cols-2 gap-1.5">
        {(catalog?.models ?? []).map((m) => (
          <Card key={m.model} icon={ICON[m.model] ?? ICON.box} label={tCode("chiral.model", m.model)} note={m.conceptual ? t("shapes.conceptual") : undefined} onClick={() => addModel(m.model)} />
        ))}
      </div>
      {catalog?.presets.length ? (
        <>
          <div className="font-semibold">{t("shapes.presets")}</div>
          <div className="grid grid-cols-2 gap-1.5">
            {catalog.presets.map((p) => (
              <Card key={p.id} icon={ICON[p.model] ?? ICON.box} label={tCode("chiral.presetName", p.id)} note={t("shapes.sourced")}
                onClick={() => { const a = applyPreset(p); place(chiralObject(a.chiral, a.sources, lookFor(a.chiral), tCode("chiral.presetName", p.id))); }} />
            ))}
          </div>
        </>
      ) : null}
      <button type="button" onClick={() => setDrawing(!drawing)}
        className={`rounded border p-2 text-left ${drawing ? "border-accent bg-accent/15" : "border-dashed border-line hover:border-accent"}`}>
        ✎ {drawing ? t("draw.on") : t("shapes.draw")}
      </button>
      <div className="font-semibold">{t("shapes.basic")}</div>
      <div className="grid grid-cols-2 gap-1.5">
        {BASIC.map((k) => (
          <Card key={k} icon={ICON[k]} label={t(`hierarchy.add${k[0].toUpperCase()}${k.slice(1)}` as never)} onClick={() => place(geometryObject(k, t(`hierarchy.add${k[0].toUpperCase()}${k.slice(1)}` as never)))} />
        ))}
      </div>
      <details open={photoOpen} className="rounded border border-line p-1.5">
        <summary className="cursor-pointer font-semibold">{t("img3d.title")}</summary>
        <div className="mt-1">
          <ImageTo3D projectId={projectId} onCreated={onDatasetCreated} />
        </div>
      </details>
      <div className="font-semibold">{t("shapes.molecule")}</div>
      <button type="button" className="rounded border border-dashed border-line p-2 text-left hover:border-accent" onClick={onOpenData}>
        {t("shapes.moleculeNote")}
      </button>
    </div>
  );
}
