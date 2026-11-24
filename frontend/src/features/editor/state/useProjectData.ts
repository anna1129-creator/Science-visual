"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { datasets as datasetApi, jobs as jobApi } from "@/lib/api/endpoints";
import { TERMINAL_JOB, type Dataset, type Job } from "@/lib/api/types";

const ACTIVE_MS = 1000;

/** 프로젝트의 데이터셋 · 작업. 진행 중인 작업이 있을 때만 1초마다 다시 읽는다. */
export function useProjectData(projectId: number | null, onReady: (dataset: Dataset) => void) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState<unknown>(null);
  const waiting = useRef(new Set<number>());
  const readyRef = useRef(onReady);
  readyRef.current = onReady;

  const refresh = useCallback(async () => {
    if (!projectId) return;
    try {
      const [ds, js] = await Promise.all([datasetApi.list(projectId), jobApi.list(projectId)]);
      setDatasets(ds);
      setJobs(js);
      setError(null);
      for (const d of ds) {
        if (waiting.current.has(d.id) && d.status !== "processing") {
          waiting.current.delete(d.id);
          if (d.status === "ready") readyRef.current(d);
        }
      }
    } catch (e) {
      setError(e);
    }
  }, [projectId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const active = jobs.some((j) => !TERMINAL_JOB.includes(j.status)) || datasets.some((d) => d.status === "processing");

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => void refresh(), ACTIVE_MS);
    return () => window.clearInterval(timer);
  }, [active, refresh]);

  /** 검증이 끝나면 장면에 넣을 데이터. */
  const addWhenReady = useCallback((id: number) => waiting.current.add(id), []);

  return { datasets, jobs, error, refresh, addWhenReady, setDatasets };
}
