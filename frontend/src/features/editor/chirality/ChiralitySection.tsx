"use client";

import { Badge, Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { SceneObject } from "@/lib/api/types";
import { Section } from "../inspector/sections";
import { useEditor } from "../state/store";
import { apparentHand, apparentHandedness, mirrorCopy, mirrorObject, mirrorSign } from "./chirality";

/** 카이랄성: 보이는 감긴 방향, 변환 속 반사 알림, 거울상으로 바꾸기 · 거울상 복제. */
export function ChiralitySection({ object }: { object: SceneObject }) {
  const { t, tCode } = useI18n();
  const scene = useEditor((s) => s.scene);
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  if (object.type === "light") return null;
  const helixHand = apparentHandedness(scene, object);
  const chiralHand = apparentHand(scene, object);
  const hand = helixHand ? t(helixHand === "right" ? "helix.right" : "helix.left") : chiralHand ? tCode(`chiral.choice.${chiralHand.field}`, chiralHand.value) : null;
  const mirrored = mirrorSign(scene, object.id) < 0;
  const isData = object.type === "dataset" || object.type === "analysis";

  const copy = () => {
    let created: string | null = null;
    edit((s) => {
      const result = mirrorCopy(s, object.id, t("chirality.mirrorSuffix"));
      created = result.newId;
      return result.scene;
    });
    if (created) select(created);
  };

  return (
    <Section title={t("chirality.title")}>
      {hand ? (
        <div className="flex items-center gap-1 text-[12px]">
          {t("chirality.apparent")}
          <Badge tone="accent">{hand}</Badge>
        </div>
      ) : null}
      {helixHand ? <p className="text-[11px] text-muted">{t("chirality.rule")}</p> : null}
      {mirrored ? (
        <Notice tone="warning">
          {t("chirality.mirrored")}
          {isData ? ` ${t("chirality.dataMirrored")}` : ""}
        </Notice>
      ) : null}
      <div className="flex flex-wrap gap-1">
        <Button onClick={() => edit((s) => mirrorObject(s, object.id))}>{t("chirality.mirror")}</Button>
        <Button onClick={copy}>{t("chirality.mirrorCopy")}</Button>
      </div>
      <p className="text-[11px] text-muted">{t("chirality.mirrorHelp")}</p>
    </Section>
  );
}
