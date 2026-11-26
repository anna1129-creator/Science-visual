import { projects, publication as publicationApi } from "@/lib/api/endpoints";
import type { AiFeature, Approval, FeatureState, VenuePolicy } from "@/lib/api/types";
import { emptyPublication } from "@/features/editor/state/defaults";
import { withApproval } from "@/features/editor/publication/publication";

/** 비용 승인 창 안에서 함께 받는 제출처 규정 확인(따로 창을 띄우지 않으려고). */
export interface PolicyGate {
  state: FeatureState;
  entry: VenuePolicy;
  record: (approval: Approval) => Promise<void>;
}

/** 편집기 밖(논문 → 영상 화면): 프로젝트를 서버에서 읽고, 확인 기록은 서버에 바로 저장. 이미 확인했으면 null. */
export async function projectGate(projectId: number, feature: AiFeature): Promise<PolicyGate | null> {
  const project = await projects.get(projectId);
  const value = project.scene.publication ?? emptyPublication();
  const check = await publicationApi.check(value, [feature]);
  const state = check.features.find((f) => f.feature === feature);
  if (!state || state.state === "confirmed") return null;
  return {
    state,
    entry: check.entry,
    record: async (approval) => {
      const fresh = await projects.get(projectId);
      await projects.saveScene(projectId, { ...fresh.scene, publication: withApproval(fresh.scene.publication, approval) }, fresh.scene_revision);
    },
  };
}

/** 편집기 안: 지금 편집 중인 장면의 규정 상태를 쓰고, 확인 기록은 편집기 저장으로(자동 저장과 판이 엇갈리지 않게). */
export async function editorGate(feature: AiFeature): Promise<PolicyGate | null> {
  const { useEditor } = await import("@/features/editor/state/store");
  const { saveScene } = await import("@/features/editor/state/useAutosave");
  const value = useEditor.getState().scene.publication ?? emptyPublication();
  const check = await publicationApi.check(value, [feature]);
  const state = check.features.find((f) => f.feature === feature);
  if (!state || state.state === "confirmed") return null;
  return {
    state,
    entry: check.entry,
    record: async (approval) => {
      useEditor.getState().edit((s) => ({ ...s, publication: withApproval(s.publication, approval) }));
      if (!(await saveScene())) throw useEditor.getState().saveError;
    },
  };
}
