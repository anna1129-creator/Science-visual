"use client";

import { useMemo } from "react";
import type { Dataset, Scene, Series } from "@/lib/api/types";
import { useEditor } from "../state/store";
import { evaluateScene } from "./evaluate";
import { seriesMembers, stepCounts } from "./keys";

/** 뷰포트에 보일 장면: 기록 미리 보기 > 애니메이션 미리 보기(재생 위치) > 지금 장면. */
export function useShownScene(datasets: Dataset[], series: Series[]): { scene: Scene; animated: boolean } {
  const live = useEditor((s) => s.scene);
  const preview = useEditor((s) => s.preview);
  const timeline = useEditor((s) => s.timeline);
  const counts = useMemo(() => stepCounts(live, datasets, series), [live, datasets, series]);
  const members = useMemo(() => seriesMembers(live, series), [live, series]);
  return useMemo(() => {
    if (preview) return { scene: preview.scene, animated: false };
    if (timeline.preview) return { scene: evaluateScene(live, timeline.time, counts, members), animated: true };
    return { scene: live, animated: false };
  }, [preview, timeline.preview, timeline.time, live, counts, members]);
}
