import { useEffect, useState } from "react";
import { publication as api } from "@/lib/api/endpoints";
import type { AiFeature, Approval, FeatureState, Publication, PublicationCheck, VenueCatalog } from "@/lib/api/types";
import { emptyPublication } from "../state/defaults";

let catalog: Promise<VenueCatalog> | null = null;

/** 제출처 목록(서버에서 한 번 읽고 기억). */
export function useVenueCatalog(): VenueCatalog | null {
  const [value, setValue] = useState<VenueCatalog | null>(null);
  useEffect(() => {
    let alive = true;
    if (!catalog) catalog = api.venues().catch((e) => ((catalog = null), Promise.reject(e)));
    catalog.then((c) => alive && setValue(c), () => undefined);
    return () => {
      alive = false;
    };
  }, []);
  return value;
}

/** 지금 제출처 설정의 기능 상태(서버가 판단, 화면은 그대로 보여 줌). */
export function usePublicationCheck(publication: Publication | undefined, used: AiFeature[] = []): { check: PublicationCheck | null; error: unknown } {
  const value = publication ?? emptyPublication();
  const key = JSON.stringify([value, used]);
  const [state, setState] = useState<{ key: string; check: PublicationCheck | null; error: unknown }>({ key: "", check: null, error: null });
  useEffect(() => {
    let alive = true;
    api.check(value, used).then(
      (check) => alive && setState({ key, check, error: null }),
      (error) => alive && setState((s) => ({ ...s, key, error })),
    );
    return () => {
      alive = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { check: state.check, error: state.error };
}

export interface Answers {
  read: boolean;
  checked_rules: boolean;
  written_permission: boolean;
  note: string;
}

/** 확인 창의 답이 규정 수준의 요구를 채우는지(서버 approval_problem 과 같은 규칙). */
export function answersComplete(state: FeatureState, answers: Answers): boolean {
  if (!answers.read) return false;
  if (state.requires === "checked_rules") return answers.checked_rules;
  if (state.requires === "written_permission") return answers.written_permission && answers.note.trim().length > 0;
  return true;
}

/** 확인 답 → 허용 기록(지금 제출처 · 규정 수준 · 규정 판에 묶임). */
export function makeApproval(state: FeatureState, answers: Answers, now: Date = new Date()): Approval {
  return {
    feature: state.feature,
    venue: state.venue,
    level: state.level,
    policy: state.policy,
    read: answers.read,
    checked_rules: state.requires === "checked_rules" ? answers.checked_rules : false,
    written_permission: state.requires === "written_permission" ? answers.written_permission : false,
    note: answers.note.trim() || null,
    approved_at: now.toISOString(),
  };
}

/** 허용 기록 더하기(예전 기록은 남겨 둔다: 어떤 확인을 받았는지 나중에 볼 수 있게). */
export function withApproval(publication: Publication | undefined, approval: Approval): Publication {
  const value = publication ?? emptyPublication();
  return { ...value, approvals: [...value.approvals, approval].slice(-200) };
}

/** 허용 취소: 지금 제출처 · 규정 판의 그 기능 기록만 지운다. */
export function withoutApproval(publication: Publication | undefined, state: FeatureState): Publication {
  const value = publication ?? emptyPublication();
  return {
    ...value,
    approvals: value.approvals.filter((a) => !(a.feature === state.feature && a.venue === state.venue && a.policy === state.policy)),
  };
}

/** 제출처 메모 · 공개할 곳: 목록에 있는 제출처는 번역된 글, 직접 입력한 제출처는 사용자가 쓴 글. */
export function venueTextKey(kind: "venueNote" | "venueWhere", venue: string | null): { prefix: `publication.${string}`; code: string } | null {
  if (venue === "custom") return null;
  return { prefix: `publication.${kind}`, code: venue ?? "undecided" };
}
