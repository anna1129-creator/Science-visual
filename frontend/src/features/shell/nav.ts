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
  { key: "simulation", label: "nav.simulation", href: "/studio", phase: 2 },
  { key: "dataviz", label: "nav.dataviz", href: "/studio", phase: 1 },
  { key: "molecular", label: "nav.molecular", href: null, phase: null },
  { key: "medical", label: "nav.medical", href: null, phase: null },
  { key: "animation", label: "nav.animation", href: "/studio?panel=timeline", phase: 4 },
  { key: "figure", label: "nav.figure", href: "/figure", phase: 5 },
  { key: "render", label: "nav.render", href: "/render", phase: 4 },
  { key: "settings", label: "nav.settings", href: "/settings", phase: 1 },
];

/** 지금 주소에서 켜질 메뉴. */
export function activeKey(pathname: string): string {
  if (pathname === "/") return "dashboard";
  if (pathname.startsWith("/projects/") || pathname.startsWith("/studio")) return "dataviz";
  if (pathname.startsWith("/projects")) return "projects";
  if (pathname.startsWith("/settings")) return "settings";
  if (pathname.startsWith("/render")) return "render";
  if (pathname.startsWith("/figure")) return "figure";
  if (pathname.startsWith("/paper")) return "paper";
  if (pathname.startsWith("/costs")) return "costs";
  return "";
}
