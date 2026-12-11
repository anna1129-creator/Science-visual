"use client";

import { editorGate } from "@/features/costs/policyGate";
import { TextToDoc } from "@/features/costs/TextToDoc";
import { useI18n } from "@/i18n/I18nProvider";
import type { Scene } from "@/lib/api/types";
import { normalizeScene } from "../state/defaults";
import { useEditor } from "../state/store";

/**
 * 글 → 3D 장면(AI, 보낼 때마다 요금 확인): 글이나 PDF 로 물체 · 재질 · 카메라 값을 정하고, 글에서 온 수마다 원문 인용을 대조해 보여 준다.
 * 결과는 편집기의 미리 보기 → [적용](실행 취소 한 번). 제출처가 있으면 잠금.
 */
export function SceneFromText({ projectId }: { projectId: number }) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const setPreview = useEditor((s) => s.setPreview);
  const edit = useEditor((s) => s.edit);
  const venue = scene.publication?.venue ?? null;
  return (
    <TextToDoc<Scene> projectId={async () => projectId} task="text_to_scene" doc={scene} gateFor={() => editorGate("ai_text_assist")}
      context={{ mode: scene.mode }} withPdf withInstruction
      locked={Boolean(venue)} lockedReason={t("ai.edit.lockedScene", { venue: venue ?? "" })}
      about={t("ft.sceneAbout")} placeholder={t("ft.scenePlaceholder")}
      onPreview={(p) => setPreview(p ? { scene: normalizeScene(p), label: t("ai.edit.previewLabel") } : null)}
      onApply={(p) => {
        setPreview(null);
        edit((s) => ({ ...normalizeScene(p), publication: s.publication, charts: s.charts }));
        useEditor.getState().send({ kind: "fit" });
      }} />
  );
}
