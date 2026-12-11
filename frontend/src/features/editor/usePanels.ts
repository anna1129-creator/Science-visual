"use client";

import { useCallback, useEffect, useState } from "react";

export type PanelSide = "left" | "right" | "bottom";
type Panels = Record<PanelSide, boolean>;

const KEY = "svs.editor.panels";
const ALL: Panels = { left: true, right: true, bottom: true };

/** 편집기 둘레 칸 보이기 · 숨기기(이 브라우저에 기억). 처음엔 모두 보임. */
export function usePanels(): [Panels, (side: PanelSide) => void] {
  const [panels, setPanels] = useState<Panels>(ALL);
  useEffect(() => {
    try {
      const saved = JSON.parse(window.localStorage.getItem(KEY) ?? "null") as Partial<Panels> | null;
      if (saved && typeof saved === "object") setPanels({ ...ALL, ...saved });
    } catch {
      /* 기억이 깨졌으면 모두 보임 */
    }
  }, []);
  const toggle = useCallback((side: PanelSide) => {
    setPanels((p) => {
      const next = { ...p, [side]: !p[side] };
      try {
        window.localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        /* 기억 못 해도 접기는 된다 */
      }
      return next;
    });
  }, []);
  return [panels, toggle];
}
