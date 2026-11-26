import { create } from "zustand";

/** 지금 고른 그래프 · 표(편집기 안에서만, 저장하지 않음). */
export const useChartSelection = create<{ chartId: string | null; tableId: string | null; setChart: (id: string | null) => void; setTable: (id: string | null) => void }>((set) => ({
  chartId: null,
  tableId: null,
  setChart: (chartId) => set({ chartId }),
  setTable: (tableId) => set({ tableId }),
}));
