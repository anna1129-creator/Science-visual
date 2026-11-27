import { create } from "zustand";

/** 화면에 직접 선 그리기 켜기 · 끄기(저장하지 않음). 켜져 있으면 화면 돌리기 대신 그리기가 된다. */
export const useDraw = create<{ drawing: boolean; setDrawing: (on: boolean) => void }>((set) => ({
  drawing: false,
  setDrawing: (drawing) => set({ drawing }),
}));
