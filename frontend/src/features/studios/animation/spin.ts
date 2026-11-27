import { create } from "zustand";
import type { Animation, ObjectKey, SceneObject, Vec3 } from "@/lib/api/types";

/** 물체 돌리기(회전 키 두 개를 저절로). 축은 물체 자신의 축(회전 칸의 X · Y · Z 순서). */
export type SpinAxis = 0 | 1 | 2;
export interface SpinSettings {
  axis: SpinAxis;
  clockwise: boolean; // 축 끝(+ 쪽)에서 바라볼 때 시계 방향
  secondsPerTurn: number;
  turns: number;
}

const round = (v: number) => Math.round(v * 1e6) / 1e6;

/**
 * 오른손 규칙: 축 + 방향으로 양(+)의 각도는 축 끝에서 볼 때 반시계 방향. 그래서 시계 방향은 음(−)의 각도.
 * 그 물체의 위치 · 크기 키는 지금 값 그대로 두 키에 넣고, 회전만 0 → ±360 × 바퀴 수. 속도가 일정하도록 키 사이를 '일정한 속도'로.
 */
export function spinAnimation(anim: Animation, obj: SceneObject, s: SpinSettings): Animation {
  const total = round(s.secondsPerTurn * s.turns);
  const start = [...obj.transform.rotation] as Vec3;
  const end = [...start] as Vec3;
  end[s.axis] = round(start[s.axis] + (s.clockwise ? -1 : 1) * 360 * s.turns);
  const base: ObjectKey = { time: 0, ...obj.transform, rotation: start, opacity: obj.opacity, visible: obj.visible };
  const old = anim.tracks.find((tr) => tr.object_id === obj.id);
  const track = { object_id: obj.id, transform: [base, { ...base, time: total, rotation: end }], color_range: old?.color_range ?? [], ...(old?.grow ? { grow: old.grow } : {}) };
  return { ...anim, tracks: [...anim.tracks.filter((tr) => tr.object_id !== obj.id), track], interpolation: "linear", duration: Math.max(total, 0.5) };
}

/** 회전축 · 방향 미리 보기(화면에 화살표). 돌리기 칸을 펼쳤을 때만. */
export const useSpinPreview = create<{ preview: { objectId: string; axis: SpinAxis; clockwise: boolean } | null; setPreview: (p: { objectId: string; axis: SpinAxis; clockwise: boolean } | null) => void }>((set) => ({
  preview: null,
  setPreview: (preview) => set({ preview }),
}));

/** 축 둘레 원호 위의 점(양의 회전 방향으로 t 가 커짐). 축 0=X, 1=Y, 2=Z. */
export function arcPoint(axis: SpinAxis, r: number, t: number): Vec3 {
  if (axis === 0) return [0, r * Math.cos(t), r * Math.sin(t)];
  if (axis === 1) return [r * Math.cos(t), 0, -r * Math.sin(t)];
  return [r * Math.cos(t), r * Math.sin(t), 0];
}
