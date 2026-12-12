import type { MessageKey } from "@/i18n/messages";
import { isMode, MODES } from "@/features/studios/modes";
import type { StudioMode } from "@/lib/api/types";

export interface NavItem {
  key: string;
  label: MessageKey;
  href: string;
}

/** 큰 칸은 둘: 영상 · 이미지. */
export const MAIN_TABS: NavItem[] = [
  { key: "video", label: "nav.video", href: "/video" },
  { key: "image", label: "nav.image", href: "/figure" },
];

/** 둘이 같이 쓰는 것들(오른쪽 작은 글씨). */
export const SIDE_LINKS: NavItem[] = [
  { key: "projects", label: "nav.projects", href: "/projects" },
  { key: "render", label: "nav.render", href: "/render" },
  { key: "costs", label: "nav.costs", href: "/costs" },
  { key: "settings", label: "nav.settings", href: "/settings" },
];

/** 영상 칸 안에서 고르는 만드는 방법: 논문으로 만들기 + 제작 모드들. */
export type VideoWay = "paper" | StudioMode;
export const VIDEO_WAYS: VideoWay[] = ["paper", "animation", ...MODES.filter((m) => m !== "animation")];
export const wayHref = (way: VideoWay) => (way === "paper" ? "/paper" : `/studio?mode=${way}`);
export const isWay = (value: unknown): value is VideoWay => value === "paper" || isMode(value);
/** 마지막에 고른 방법을 기억해 [영상] 을 누르면 그 화면부터. */
export const LAST_WAY = "svs.videoWay";

/** 지금 주소에서 켜질 칸. */
export function activeKey(pathname: string): string {
  if (/^\/(video|paper|studio|projects\/)/.test(pathname)) return "video";
  if (pathname.startsWith("/figure")) return "image";
  return SIDE_LINKS.find((l) => pathname.startsWith(l.href))?.key ?? "";
}
