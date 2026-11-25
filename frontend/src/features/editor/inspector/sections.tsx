"use client";

import type { ReactNode } from "react";
import { Field, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { MeasuredMetal, SceneObject, ShapeKind, Vec3 } from "@/lib/api/types";
import { METAL_LOOK } from "../chirality/structures/catalog";
import { HelixFields } from "../chirality/HelixFields";
import { HELIX_DEFAULTS } from "../state/defaults";
import { NumberField } from "./NumberField";

/** 접히는 묶음. */
export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details open className="border-b border-line">
      <summary className="cursor-pointer px-3 py-2 text-[11px] font-semibold tracking-wide text-muted uppercase select-none">{title}</summary>
      <div className="flex flex-col gap-2 px-3 pb-3">{children}</div>
    </details>
  );
}

const AXES = ["X", "Y", "Z"];

/** X · Y · Z 세 칸. */
export function Vec3Field({
  label,
  value,
  min,
  max,
  step,
  onCommit,
  check,
}: {
  label: string;
  value: Vec3;
  min: number;
  max: number;
  step?: number;
  onCommit: (value: Vec3) => void;
  check?: (value: number) => MessageKey | null;
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-[11px] font-medium">{label}</span>
      {AXES.map((axis, i) => (
        <NumberField
          key={axis}
          label={axis}
          value={value[i]}
          min={min}
          max={max}
          step={step}
          check={check}
          onCommit={(v) => {
            const next = [...value] as Vec3;
            next[i] = v;
            onCommit(next);
          }}
        />
      ))}
    </div>
  );
}

type Patch = (patch: Partial<SceneObject>) => void;

/** 이름 · 보이기 · 잠금. */
export function ObjectSection({ object, patch }: { object: SceneObject; patch: Patch }) {
  const { t } = useI18n();
  return (
    <Section title={`${t("inspector.object")} · ${t(`type.${object.type}`)}`}>
      <Field label={t("common.name")}>
        <TextInput
          key={object.id + object.name}
          defaultValue={object.name}
          maxLength={120}
          onBlur={(e) => {
            const name = e.target.value.trim();
            if (name && name !== object.name) patch({ name });
          }}
          onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        />
      </Field>
      <div className="flex gap-4">
        <Toggle label={t("inspector.visible")} checked={object.visible} onChange={(visible) => patch({ visible })} />
        <Toggle label={t("inspector.locked")} checked={object.locked} onChange={(locked) => patch({ locked })} />
      </div>
      {object.locked ? <p className="text-[11px] text-muted">{t("inspector.lockedNote")}</p> : null}
    </Section>
  );
}

/** 위치 · 회전 · 크기. */
export function TransformSection({ object, patch, extent }: { object: SceneObject; patch: Patch; extent: number }) {
  const { t } = useI18n();
  const tr = object.transform;
  const set = (key: "position" | "rotation" | "scale", value: Vec3) => patch({ transform: { ...tr, [key]: value } });
  return (
    <Section title={t("inspector.transform")}>
      <Vec3Field label={t("inspector.position")} value={tr.position} min={-extent} max={extent} onCommit={(v) => set("position", v)} />
      <Vec3Field label={t("inspector.rotation")} value={tr.rotation} min={-180} max={180} step={1} onCommit={(v) => set("rotation", v)} />
      <Vec3Field
        label={t("inspector.scale")}
        value={tr.scale}
        min={0.01}
        max={10}
        step={0.01}
        check={(v) => (Math.abs(v) < 1e-9 ? "inspector.zeroScale" : null)}
        onCommit={(v) => set("scale", v)}
      />
      {object.type === "dataset" || object.type === "analysis" ? <p className="text-[11px] text-muted">{t("inspector.transformNote")}</p> : null}
    </Section>
  );
}

/** 겉모습. */
export function AppearanceSection({ object, patch, isPoints, colorless = false }: { object: SceneObject; patch: Patch; isPoints: boolean; colorless?: boolean }) {
  const { t } = useI18n();
  const m = object.material;
  return (
    <Section title={t("inspector.appearance")}>
      <NumberField label={t("inspector.opacity")} value={object.opacity} min={0} max={1} step={0.01} check={(v) => (v < 0 || v > 1 ? "inspector.invalidNumber" : null)} onCommit={(opacity) => patch({ opacity })} />
      {isPoints ? null : <Toggle label={t("inspector.wireframe")} checked={object.wireframe} onChange={(wireframe) => patch({ wireframe })} />}
      {colorless ? null : (
        <Field label={t("inspector.baseColor")}>
          <input type="color" className="h-7 w-full" value={m.base_color} onChange={(e) => patch({ material: { ...m, base_color: e.target.value } })} />
        </Field>
      )}
      {isPoints ? null : (
        <>
          <NumberField label={t("inspector.roughness")} value={m.roughness} min={0} max={1} step={0.01} check={(v) => (v < 0 || v > 1 ? "inspector.invalidNumber" : null)} onCommit={(roughness) => patch({ material: { ...m, roughness } })} />
          <NumberField label={t("inspector.metalness")} value={m.metalness} min={0} max={1} step={0.01} check={(v) => (v < 0 || v > 1 ? "inspector.invalidNumber" : null)} onCommit={(metalness) => patch({ material: { ...m, metalness } })} />
          {object.type === "geometry" && object.shape?.kind !== "chiral" ? (
            <Field label={t("inspector.measuredMetal")} hint={t("inspector.measuredMetalHint")}>
              <Select
                value={m.measured_metal ?? ""}
                onChange={(e) => {
                  const metal = (e.target.value || null) as MeasuredMetal | null;
                  patch({ material: metal ? { ...METAL_LOOK[metal], measured_metal: metal } : { ...m, measured_metal: null } });
                }}
              >
                <option value="">{t("inspector.measuredMetalNone")}</option>
                {(["Au", "Ag", "Pd", "Pt"] as const).map((metal) => (
                  <option key={metal} value={metal}>
                    {t(`chiral.choice.material.${metal}`)}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
        </>
      )}
    </Section>
  );
}

/** 기본 도형 모양 · 크기. */
export function GeometrySection({ object, patch }: { object: SceneObject; patch: Patch }) {
  const { t } = useI18n();
  const shape = object.shape!;
  return (
    <Section title={t("inspector.geometry")}>
      <Field label={t("inspector.shape")}>
        <Select
          value={shape.kind}
          onChange={(e) => {
            const kind = e.target.value as ShapeKind;
            patch({ shape: { ...shape, kind, ...(kind === "helix" && !shape.helix ? { helix: { ...HELIX_DEFAULTS } } : {}) } });
          }}
        >
          <option value="box">{t("shape.box")}</option>
          <option value="sphere">{t("shape.sphere")}</option>
          <option value="plane">{t("shape.plane")}</option>
          <option value="helix">{t("shape.helix")}</option>
        </Select>
      </Field>
      {shape.kind === "helix" && shape.helix ? (
        <HelixFields helix={shape.helix} onChange={(helix) => patch({ shape: { ...shape, helix } })} />
      ) : (
        <Vec3Field
          label={t("inspector.size")}
          value={shape.size}
          min={0.01}
          max={10}
          step={0.01}
          check={(v) => (v <= 0 ? "inspector.invalidNumber" : null)}
          onCommit={(size) => patch({ shape: { ...shape, size } })}
        />
      )}
    </Section>
  );
}

/** 조명. */
export function LightSection({ object, patch }: { object: SceneObject; patch: Patch }) {
  const { t } = useI18n();
  const light = object.light!;
  return (
    <Section title={t("inspector.light")}>
      <Field label={t("inspector.lightKind")}>
        <Select value={light.kind} onChange={(e) => patch({ light: { ...light, kind: e.target.value as typeof light.kind } })}>
          <option value="directional">{t("light.directional")}</option>
          <option value="ambient">{t("light.ambient")}</option>
        </Select>
      </Field>
      <NumberField label={t("inspector.intensity")} value={light.intensity} min={0} max={5} step={0.05} check={(v) => (v < 0 || v > 20 ? "inspector.invalidNumber" : null)} onCommit={(intensity) => patch({ light: { ...light, intensity } })} />
      <Field label={t("inspector.color")}>
        <input type="color" className="h-7 w-full" value={light.color} onChange={(e) => patch({ light: { ...light, color: e.target.value } })} />
      </Field>
    </Section>
  );
}
