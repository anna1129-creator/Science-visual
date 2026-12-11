import type { Tool } from "./Stage";

/** 도구 아이콘(24×24, 선 아이콘). 바깥 파일 · 글꼴 없이. */
const PATHS: Record<Tool, React.ReactNode> = {
  select: <path d="M5 3l12 8-5 1.5L9.5 18z" />,
  hand: <path d="M8 13V6a1.5 1.5 0 013 0v5M11 11V4.5a1.5 1.5 0 013 0V11M14 11V6a1.5 1.5 0 013 0v7c0 4-2.5 7-6 7s-5-2-7-5l-1.5-2.5a1.5 1.5 0 012.5-1.5L8 13" />,
  inset: <><rect x="3" y="3" width="7" height="7" /><rect x="11" y="11" width="10" height="10" /><path d="M10 3l11 8M10 10l1 11" strokeDasharray="2 2" /></>,
  eyedropper: <><path d="M14 4l6 6-2 2-6-6z" /><path d="M13 7L5 15v4h4l8-8" /></>,
  text: <path d="M5 5h14M12 5v14M9 19h6" />,
  label: <><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M9 16l3-8 3 8M10 13.5h4" /></>,
  arrow: <path d="M5 19L19 5M11 5h8v8" />,
  line: <path d="M5 19L19 5" />,
  rect: <rect x="4" y="6" width="16" height="12" rx="1" />,
  ellipse: <ellipse cx="12" cy="12" rx="8" ry="6" />,
  shape: <><path d="M12 3l3 6 6 .8-4.5 4.2 1.2 6.5L12 17.3 6.3 20.5 7.5 14 3 9.8 9 9z" /></>,
  pen: <><path d="M12 3l5 9-5 9-5-9z" /><circle cx="12" cy="12" r="1.5" /><path d="M12 3v7.5" /></>,
  scale_bar: <><path d="M4 15h16" strokeWidth="3" /><path d="M8 10h8" /></>,
  crop: <path d="M7 3v14h14M3 7h14v14" />,
  measure: <><path d="M4 17L17 4l3 3L7 20z" /><path d="M8 13l2 2M11 10l2 2M14 7l2 2" /></>,
  region_adjust: <><rect x="4" y="4" width="16" height="16" strokeDasharray="3 2" /><circle cx="12" cy="12" r="3" /><path d="M12 6v1.5M12 16.5V18M6 12h1.5M16.5 12H18" /></>,
  erase: <><path d="M14 4l6 6-9 9H6l-3-3z" /><path d="M9 9l6 6M11 19h9" /></>,
  clone: <><rect x="3" y="3" width="11" height="11" rx="1" /><rect x="10" y="10" width="11" height="11" rx="1" strokeDasharray="3 2" /></>,
};

export function ToolIcon({ tool }: { tool: Tool }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {PATHS[tool]}
    </svg>
  );
}
