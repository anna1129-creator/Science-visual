import type { MessageKey } from "@/i18n/messages";

export interface NavItem {
  key: string;
  label: MessageKey;
  href: string | null;
  phase: number | null;
}

/** 문서의 메인 메뉴 10개 + 논문 → 영상(6단계). href 가 null 이면 아직 없는 기능(눌리지 않음). */
export const NAV_ITEMS: NavItem[] = [
  { key: "dashboard", label: "nav.dashboard", href: "/", phase: 1 },
  { key: "projects", label: "nav.projects", href: "/projects", phase: 1 },
  { key: "paper", label: "nav.paper", href: "/paper", phase: 6 },
  { key: "costs", label: "nav.costs", href: "/costs", phase: 6 },
  { key: "simulation", label: "nav.simulation", href: "/studio?mode=simulation", phase: 2 },
  { key: "dataviz", label: "nav.dataviz", href: "/studio?mode=dataviz", phase: 1 },
  { key: "molecular", label: "nav.molecular", href: "/studio?mode=molecular", phase: 6 },
  { key: "medical", label: "nav.medical", href: null, phase: null },
  { key: "animation", label: "nav.animation", href: "/studio?mode=animation", phase: 4 },
  { key: "figure", label: "nav.figure", href: "/figure", phase: 5 },
  { key: "render", label: "nav.render", href: "/render", phase: 4 },
  { key: "settings", label: "nav.settings", href: "/settings", phase: 1 },
];

const MODE_KEY: Record<string, string> = { animation: "animation", molecular: "molecular", dataviz: "dataviz", simulation: "simulation" };

/** 지금 주소에서 켜질 메뉴. 편집기 · 스튜디오는 프로젝트 모드(mode)에 맞는 메뉴(모르면 데이터 시각화). */
export function activeKey(pathname: string, mode?: string | null): string {
  if (pathname === "/") return "dashboard";
  if (pathname.startsWith("/projects/") || pathname.startsWith("/studio")) return MODE_KEY[mode ?? ""] ?? "dataviz";
  if (pathname.startsWith("/projects")) return "projects";
  if (pathname.startsWith("/settings")) return "settings";
  if (pathname.startsWith("/render")) return "render";
  if (pathname.startsWith("/figure")) return "figure";
  if (pathname.startsWith("/paper")) return "paper";
  if (pathname.startsWith("/costs")) return "costs";
  return "";
}
