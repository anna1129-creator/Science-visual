"use client";

import { useState } from "react";
import { Badge, Button, KeyValues, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { datasets as datasetApi } from "@/lib/api/endpoints";
import type { ChiralityStatus, Dataset, SceneObject, Vec3 } from "@/lib/api/types";
import { mirrorSign } from "../chirality/chirality";
import { Section } from "../inspector/sections";
import { useEditor } from "../state/store";
import { apparentLabel, besideMirror } from "./molecule";

const SHOWN = 50;
const TONE: Record<ChiralityStatus, "accent" | "info" | "muted" | "warn"> = { chiral: "accent", meso: "info", achiral: "muted", undetermined: "warn" };

/** 분자 정보 · 카이랄 판정 · 입체 중심 R/S · 거울상 이성질체 파일 만들기. */
export function MoleculeSection({ object, dataset, onCreated }: { object: SceneObject; dataset: Dataset; onCreated: (id: number, position: Vec3 | null) => void }) {
  const { t, tError } = useI18n();
  const scene = useEditor((s) => s.scene);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [created, setCreated] = useState<string | null>(null);
  const mol = dataset.meta?.molecule;
  if (!mol) return null;
  const stereo = mol.stereo;
  const mirrored = mirrorSign(scene, object.id) < 0;

  const makeMirror = async () => {
    setBusy(true);
    setError(null);
    try {
      const job = await datasetApi.mirror(dataset.id);
      setCreated(job.dataset.filename);
      onCreated(job.dataset.id, besideMirror(object, dataset));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section title={t("molecule.title")}>
      <KeyValues
        rows={[
          [t("molecule.formula"), mol.formula],
          [t("molecule.atoms"), t("molecule.atomCount", { atoms: mol.atoms, heavy: mol.heavy_atoms })],
          [t("molecule.bonds"), String(mol.bonds)],
          [t("molecule.coordinates"), t(mol.dimension === "3d" ? "molecule.coords3d" : "molecule.coords2d")],
          ...(mol.title ? [[t("molecule.fileTitle"), mol.title] as [string, string]] : []),
        ]}
      />
      <div className="flex flex-wrap items-center gap-1 text-[12px]">
        <Badge tone={TONE[stereo.status]}>{t(`molecule.status.${stereo.status}` as MessageKey)}</Badge>
        <span className="text-muted">{t(`molecule.statusHelp.${stereo.status}` as MessageKey, { count: stereo.unassigned })}</span>
      </div>
      <p className="text-[11px] text-muted">{t(stereo.source === "3d_coordinates" ? "molecule.source3d" : "molecule.source2d")}</p>
      {mirrored ? <Notice tone="warning">{t("molecule.mirroredView")}</Notice> : null}
      {stereo.centers.length ? (
        <table className="w-full text-[11px]">
          <thead className="text-muted">
            <tr>
              <th className="text-left font-normal">{t("molecule.atom")}</th>
              <th className="text-left font-normal">{t("molecule.element")}</th>
              <th className="text-left font-normal">{t(mirrored ? "molecule.labelShown" : "molecule.label")}</th>
            </tr>
          </thead>
          <tbody className="num">
            {stereo.centers.slice(0, SHOWN).map((c) => (
              <tr key={c.atom}>
                <td>{c.atom + 1}</td>
                <td>{c.element}</td>
                <td className="font-semibold">
                  {apparentLabel(c.label, mirrored)}
                  {mirrored && apparentLabel(c.label, true) !== c.label ? <span className="font-normal text-muted"> ({t("molecule.inFile", { label: c.label })})</span> : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-[11px] text-muted">{t("molecule.noCenters")}</p>
      )}
      {stereo.centers.length > SHOWN ? <p className="text-[11px] text-muted">{t("molecule.more", { count: stereo.centers.length - SHOWN })}</p> : null}
      {stereo.double_bonds.length ? (
        <p className="text-[11px]">
          {t("molecule.doubleBonds")}: {stereo.double_bonds.map((b) => `${b.atoms[0] + 1}=${b.atoms[1] + 1} ${b.label}`).join(", ")}
        </p>
      ) : null}
      <p className="num text-[11px] break-all text-muted">SMILES: {stereo.smiles}</p>
      <p className="text-[11px] text-muted">{t("molecule.labelsNote")}</p>
      <div className="flex flex-col gap-1">
        <Button disabled={busy} onClick={() => void makeMirror()}>
          {t("molecule.makeMirror")}
        </Button>
        <p className="text-[11px] text-muted">{t("molecule.makeMirrorHelp")}</p>
      </div>
      {created ? <Notice tone="info">{t("molecule.mirrorCreated", { file: created })}</Notice> : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      <details className="text-[11px] text-muted">
        <summary>{t("molecule.method")}</summary>
        <p>{stereo.method}</p>
        <p>{stereo.rule}</p>
      </details>
    </Section>
  );
}
