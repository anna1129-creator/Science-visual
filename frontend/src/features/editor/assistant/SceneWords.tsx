"use client";

import { editorGate } from "@/features/costs/policyGate";
import { EditByWords } from "@/features/costs/EditByWords";
import { useI18n } from "@/i18n/I18nProvider";
import type { Scene } from "@/lib/api/types";
import { normalizeScene } from "../state/defaults";
import { useEditor } from "../state/store";

/**
 * 3D 장면 · 영상 말로 고치기(AI): 3D 화면 아래 막대. 결과는 편집기의 미리 보기로 보이고 [적용]하면 실행 취소 한 번짜리 편집.
 * 규칙으로 알아듣는 무료 '말로 편집' 탭(ChatEditPanel)과 따로 있다. 제출처가 있으면 잠금.
 */
export function SceneWords({ projectId }: { projectId: number }) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const selectedId = useEditor((s) => s.selectedId);
  const time = useEditor((s) => s.timeline.time);
  const setPreview = useEditor((s) => s.setPreview);
  const edit = useEditor((s) => s.edit);
  const venue = scene.publication?.venue ?? null;
  return (
    <EditByWords<Scene> projectId={async () => projectId} target="scene" doc={scene} gateFor={() => editorGate("ai_text_assist")}
      context={{ mode: scene.mode, selected_object_id: selectedId, playhead_seconds: Number(time.toFixed(3)), duration_seconds: scene.animation.duration }}
      locked={Boolean(venue)} lockedReason={t("ai.edit.lockedScene", { venue: venue ?? "" })} placeholder={t("ai.edit.scenePlaceholder")}
      onPreview={(p) => setPreview(p ? { scene: normalizeScene(p), label: t("ai.edit.previewLabel") } : null)}
      onApply={(p) => {
        setPreview(null);
        // 제출처 확인 기록은 요금 승인 중에 편집기에 새로 남았을 수 있어 지금 것을 지킨다
        edit((s) => ({ ...normalizeScene(p), publication: s.publication, charts: s.charts }));
      }} />
  );
}
