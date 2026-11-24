"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { datasets as datasetApi, jobs as jobApi, series as seriesApi } from "@/lib/api/endpoints";
import { TERMINAL_JOB, type Dataset, type Job, type Series } from "@/lib/api/types";
import { useViewport } from "../viewport/viewportStore";

const ACTIVE_MS = 1000;

/** 프로젝트의 데이터셋 · 작업. 진행 중인 작업이 있을 때만 1초마다 다시 읽는다. */
export function useProjectData(projectId: number | null, onReady: (dataset: Dataset) => void) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [series, setSeries] = useState<Series[]>([]);
  const refreshNonce = useViewport((s) => s.refreshNonce);
  const [error, setError] = useState<unknown>(null);
  const waiting = useRef(new Set<number>());
  const readyRef = useRef(onReady);
  readyRef.current = onReady;

  const refresh = useCallback(async () => {
    if (!projectId) return;
    try {
      const [ds, js, ss] = await Promise.all([datasetApi.list(projectId), jobApi.list(projectId), seriesApi.list(projectId)]);
      setDatasets(ds);
      setJobs(js);
      setSeries(ss);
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
  }, [refresh, refreshNonce]);

  const active = jobs.some((j) => !TERMINAL_JOB.includes(j.status)) || datasets.some((d) => d.status === "processing");

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => void refresh(), ACTIVE_MS);
    return () => window.clearInterval(timer);
  }, [active, refresh]);

  /** 검증이 끝나면 장면에 넣을 데이터. */
  const addWhenReady = useCallback((id: number) => waiting.current.add(id), []);

  return { datasets, jobs, series, error, refresh, addWhenReady, setDatasets };
}
