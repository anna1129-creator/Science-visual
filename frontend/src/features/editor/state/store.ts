import { create } from "zustand";
import type { Project, Scene } from "@/lib/api/types";
import { pruneAnimation } from "../animation/evaluate";
import { emptyScene, normalizeScene } from "./defaults";
import { nextHistory, type HistoryEntry } from "./history";

export type GizmoMode = "translate" | "rotate" | "scale";
export type SaveState = "idle" | "saving" | "error" | "conflict";
export type ViewCommand = { kind: "fit" } | { kind: "preset"; preset: string };

/** 타임라인 재생 상태(저장하지 않음). preview 가 켜져 있으면 뷰포트가 그 시각의 장면을 보여 준다. */
export interface TimelineState {
  time: number;
  playing: boolean;
  preview: boolean;
}

interface EditorState {
  projectId: number | null;
  projectName: string;
  scene: Scene;
  revision: number;
  changes: number;
  savedChanges: number;
  saveState: SaveState;
  saveError: unknown;
  selectedId: string | null;
  checked: string[];
  gizmo: GizmoMode;
  wireframeAll: boolean;
  command: (ViewCommand & { nonce: number }) | null;
  past: HistoryEntry[];
  future: HistoryEntry[];
  preview: { scene: Scene; label: string } | null;
  timeline: TimelineState;
  setTimeline: (patch: Partial<TimelineState>) => void;
  load: (project: Project) => void;
  undo: () => void;
  redo: () => void;
  goBack: (steps: number) => void;
  setPreview: (preview: { scene: Scene; label: string } | null) => void;
  edit: (change: (scene: Scene) => Scene) => void;
  select: (id: string | null) => void;
  toggleChecked: (id: string) => void;
  clearChecked: () => void;
  setGizmo: (mode: GizmoMode) => void;
  setWireframeAll: (value: boolean) => void;
  send: (command: ViewCommand) => void;
  saving: () => void;
  saved: (revision: number, changes: number) => void;
  failed: (error: unknown, conflict: boolean) => void;
}

/** 편집기 상태. changes 와 savedChanges 가 다르면 저장할 것이 있다. */
export const useEditor = create<EditorState>((set) => ({
  projectId: null,
  projectName: "",
  scene: emptyScene(),
  revision: 0,
  changes: 0,
  savedChanges: 0,
  saveState: "idle",
  saveError: null,
  selectedId: null,
  checked: [],
  gizmo: "translate",
  wireframeAll: false,
  command: null,
  past: [],
  future: [],
  preview: null,
  timeline: { time: 0, playing: false, preview: false },
  setTimeline: (patch) => set((state) => ({ timeline: { ...state.timeline, ...patch } })),
  load: (project) =>
    set({
      projectId: project.id,
      projectName: project.name,
      scene: normalizeScene(project.scene),
      timeline: { time: 0, playing: false, preview: false },
      revision: project.scene_revision,
      changes: 0,
      savedChanges: 0,
      saveState: "idle",
      saveError: null,
      selectedId: null,
      checked: [],
      past: [],
      future: [],
      preview: null,
      command: project.scene.camera ? null : { kind: "fit", nonce: Date.now() },
    }),
  edit: (change) =>
    set((state) => {
      const changed = change(state.scene);
      if (changed === state.scene) return {};
      const scene = pruneAnimation(changed);
      const alive = new Set(scene.objects.map((o) => o.id));
      const past = nextHistory(state.past, state.scene, scene, Date.now());
      return {
        scene,
        past,
        future: past === state.past ? state.future : [],
        changes: state.changes + 1,
        selectedId: state.selectedId && alive.has(state.selectedId) ? state.selectedId : null,
        checked: state.checked.filter((id) => alive.has(id)),
      };
    }),
  undo: () =>
    set((state) => {
      const entry = state.past[state.past.length - 1];
      if (!entry) return {};
      return {
        scene: entry.scene,
        past: state.past.slice(0, -1),
        future: [...state.future, { ...entry, scene: state.scene }],
        changes: state.changes + 1,
        preview: null,
      };
    }),
  redo: () =>
    set((state) => {
      const entry = state.future[state.future.length - 1];
      if (!entry) return {};
      return {
        scene: entry.scene,
        future: state.future.slice(0, -1),
        past: [...state.past, { ...entry, scene: state.scene }],
        changes: state.changes + 1,
        preview: null,
      };
    }),
  goBack: (steps) => {
    for (let i = 0; i < steps; i += 1) useEditor.getState().undo();
  },
  setPreview: (preview) => set({ preview }),
  select: (id) => set({ selectedId: id }),
  toggleChecked: (id) =>
    set((state) => ({ checked: state.checked.includes(id) ? state.checked.filter((c) => c !== id) : [...state.checked, id] })),
  clearChecked: () => set({ checked: [] }),
  setGizmo: (gizmo) => set({ gizmo }),
  setWireframeAll: (wireframeAll) => set({ wireframeAll }),
  send: (command) => set({ command: { ...command, nonce: Date.now() + Math.random() } }),
  saving: () => set({ saveState: "saving", saveError: null }),
  saved: (revision, changes) => set({ revision, savedChanges: changes, saveState: "idle", saveError: null }),
  failed: (saveError, conflict) => set({ saveState: conflict ? "conflict" : "error", saveError }),
}));

/** 저장하지 않은 변경이 있는지. */
export function isDirty(state: { changes: number; savedChanges: number }): boolean {
  return state.changes !== state.savedChanges;
}
