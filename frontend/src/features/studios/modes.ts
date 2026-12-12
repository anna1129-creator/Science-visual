import type { StudioMode } from "@/lib/api/types";

/** 세 제작 모드. 공통(프로젝트 · 논문 · 비용 · 출력)은 같이 쓰고, 편집 칸 · 올릴 파일은 모드마다 다르다. */
export const MODES: StudioMode[] = ["molecular", "dataviz", "animation", "simulation"];

export const MODE_ACCENT: Record<StudioMode, string> = { animation: "#b48cff", molecular: "#f2a65a", dataviz: "#4fb3ff", simulation: "#43cf94" };

export type LeftTab = "shapes" | "tables" | "scene" | "data" | "compute";
export type RightTab = "scenes" | "build" | "words" | "chart" | "style" | "paper" | "inspector" | "assistant" | "chat" | "presets" | "versions" | "publication";
export type BottomTab = "shots" | "timeline" | "jobs" | "nodes" | "history";

/** 모드별 편집기 배치: 첫 칸이 처음 열리는 칸. 쓰지 않는 칸은 아예 보이지 않는다. */
export const LAYOUT: Record<StudioMode, { left: LeftTab[]; right: RightTab[]; bottom: BottomTab[] }> = {
  animation: { left: ["shapes", "scene", "data"], right: ["scenes", "build", "words", "chat", "style", "paper", "assistant", "versions", "publication"], bottom: ["shots", "timeline", "jobs", "history"] },
  molecular: { left: ["shapes", "scene", "data"], right: ["scenes", "build", "words", "chat", "style", "paper", "assistant", "versions", "publication"], bottom: ["shots", "timeline", "jobs", "history"] },
  dataviz: { left: ["tables", "data", "scene"], right: ["chart", "scenes", "build", "style", "inspector", "paper", "presets", "assistant", "versions", "publication"], bottom: ["shots", "timeline", "jobs", "nodes", "history"] },
  simulation: { left: ["compute", "data", "scene"], right: ["scenes", "build", "style", "inspector", "paper", "presets", "versions", "publication"], bottom: ["jobs", "timeline", "history"] },
};

/** 모드별로 올릴 수 있는 파일 분류(capabilities.formats 의 category). 논문 PDF 는 어느 모드든 받는다. */
export const UPLOAD_CATEGORIES: Record<StudioMode, string[]> = {
  animation: ["molecular"],
  molecular: ["molecular"],
  dataviz: ["simulation"], // CSV · 엑셀은 '표' 칸(그래프)으로
  simulation: ["simulation"],
};

export const isMode = (value: unknown): value is StudioMode => typeof value === "string" && (MODES as string[]).includes(value);

export const lastProjectKey = (mode: StudioMode) => `svs.lastProject.${mode}`;

/** 새 프로젝트를 만든 뒤 갈 곳: 3D 애니메이션은 논문 넣기부터, 나머지는 편집기. */
/** 새 프로젝트는 편집기로. 3D 모드에서 장면이 비어 있으면 편집기가 시작 방법(논문 · 사진 · 빈 장면)을 묻는다. */
export const afterCreate = (_mode: StudioMode, id: number) => `/projects/${id}`;
