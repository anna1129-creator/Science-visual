"use client";

import { useCallback, useEffect, useRef } from "react";
import { ApiError } from "@/lib/api/client";
import { projects } from "@/lib/api/endpoints";
import { isDirty, useEditor } from "./store";

const DELAY_MS = 1200;

/** 장면이 바뀌면 잠시 뒤 저장. 다른 창이 먼저 저장했으면(409) 멈추고 알린다. */
export function useAutosave() {
  const changes = useEditor((s) => s.changes);
  const saveState = useEditor((s) => s.saveState);
  const busy = useRef<Promise<boolean> | null>(null);

  const save = useCallback(async (): Promise<boolean> => {
    if (busy.current) await busy.current;
    const state = useEditor.getState();
    if (!state.projectId || state.saveState === "conflict") return false;
    if (!isDirty(state)) return true;
    const counter = state.changes;
    state.saving();
    const job = (async () => {
      try {
        const res = await projects.saveScene(state.projectId!, state.scene, state.revision);
        useEditor.getState().saved(res.scene_revision, counter);
        return true;
      } catch (e) {
        useEditor.getState().failed(e, e instanceof ApiError && e.code === "scene_conflict");
        return false;
      }
    })();
    busy.current = job;
    const ok = await job;
    busy.current = null;
    return ok;
  }, []);

  useEffect(() => {
    if (saveState !== "idle" || !isDirty(useEditor.getState())) return;
    const timer = window.setTimeout(() => void save(), DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [changes, saveState, save]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (isDirty(useEditor.getState())) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);

  return save;
}
