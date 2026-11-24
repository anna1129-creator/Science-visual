import { create } from "zustand";
import type { Project, Scene } from "@/lib/api/types";
import { emptyScene } from "./defaults";

export type GizmoMode = "translate" | "rotate" | "scale";
export type SaveState = "idle" | "saving" | "error" | "conflict";
export type ViewCommand = { kind: "fit" } | { kind: "preset"; preset: string };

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
  load: (project: Project) => void;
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
  load: (project) =>
    set({
      projectId: project.id,
      projectName: project.name,
      scene: project.scene,
      revision: project.scene_revision,
      changes: 0,
      savedChanges: 0,
      saveState: "idle",
      saveError: null,
      selectedId: null,
      checked: [],
      command: project.scene.camera ? null : { kind: "fit", nonce: Date.now() },
    }),
  edit: (change) =>
    set((state) => {
      const scene = change(state.scene);
      if (scene === state.scene) return {};
      const alive = new Set(scene.objects.map((o) => o.id));
      return {
        scene,
        changes: state.changes + 1,
        selectedId: state.selectedId && alive.has(state.selectedId) ? state.selectedId : null,
        checked: state.checked.filter((id) => alive.has(id)),
      };
    }),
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
