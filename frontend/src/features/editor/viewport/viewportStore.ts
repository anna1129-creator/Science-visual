import type { Object3D } from "three";
import { create } from "zustand";

export interface ColorInfo {
  min: number;
  max: number;
  nan: number;
  outside: number;
}

export interface LoadInfo {
  state: "loading" | "ready" | "failed";
  error?: unknown;
}

interface ViewportState {
  objects: Record<string, Object3D>;
  colors: Record<string, ColorInfo>;
  loads: Record<string, LoadInfo>;
  bounds: number[] | null;
  geometryVersion: number;
  capture: (() => string) | null;
  register: (id: string, object: Object3D | null) => void;
  setColor: (id: string, info: ColorInfo | null) => void;
  setLoad: (id: string, info: LoadInfo | null) => void;
  setBounds: (bounds: number[] | null) => void;
  geometryLoaded: () => void;
  setCapture: (capture: (() => string) | null) => void;
}

/** 저장하지 않는 뷰포트 정보(3D 물체 · 색 범위 · 불러오기 상태). */
export const useViewport = create<ViewportState>((set) => ({
  objects: {},
  colors: {},
  loads: {},
  bounds: null,
  geometryVersion: 0,
  capture: null,
  register: (id, object) =>
    set((s) => {
      if (object) return s.objects[id] === object ? {} : { objects: { ...s.objects, [id]: object } };
      if (!(id in s.objects)) return {};
      const { [id]: _gone, ...rest } = s.objects;
      return { objects: rest };
    }),
  setColor: (id, info) =>
    set((s) => {
      if (info) return { colors: { ...s.colors, [id]: info } };
      const { [id]: _gone, ...rest } = s.colors;
      return { colors: rest };
    }),
  setLoad: (id, info) =>
    set((s) => {
      if (info) return { loads: { ...s.loads, [id]: info } };
      const { [id]: _gone, ...rest } = s.loads;
      return { loads: rest };
    }),
  setBounds: (bounds) => set({ bounds }),
  geometryLoaded: () => set((s) => ({ geometryVersion: s.geometryVersion + 1 })),
  setCapture: (capture) => set({ capture }),
}));
