/** 과학 시뮬레이션 스튜디오(서버 app/simsolvers 와 같은 모양). */
import { create } from "zustand";

export interface SimParam {
  name: string;
  unit: string;
  default: number | string;
  min: number | null;
  max: number | null;
  group: "physics" | "initial" | "boundary" | "numerics";
  kind: "number" | "choice";
  choices: string[] | null;
}
export interface SimModel { id: string; engine: string; params: SimParam[] }
export interface SimCheck { check: string; value: number; limit: number; passed: boolean }
export interface SimRun {
  id: string;
  model: string;
  engine: string;
  label: string;
  status: "running" | "done" | "failed";
  progress: number;
  passed?: boolean;
  kind: "computed";
  created_at: string;
  params?: Record<string, number | string>;
  checks?: SimCheck[];
  warnings?: { code: string; params: Record<string, unknown> }[];
  plan?: Record<string, number>;
  summary?: Record<string, number>;
  series?: Record<string, number[]>;
  profile?: Record<string, number[]> | null;
  error?: { code: string; params: Record<string, unknown> } | null;
}
export interface SimFrame { index: number; count: number; time: number; x: number[]; c: number[][]; c_max: number }

export const useSimSelection = create<{ runId: string | null; setRun: (id: string | null) => void }>((set) => ({
  runId: null,
  setRun: (runId) => set({ runId }),
}));

/** 화면용 숫자(아주 크거나 작은 값은 지수 표기). */
export const sci = (v: number) => (v !== 0 && (Math.abs(v) < 1e-3 || Math.abs(v) >= 1e5) ? v.toExponential(3) : String(Number(v.toPrecision(6))));
