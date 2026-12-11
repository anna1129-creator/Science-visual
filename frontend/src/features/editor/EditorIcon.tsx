/** 편집기 아이콘(24×24 선 아이콘, 바깥 파일 · 글꼴 없이). 이름 · 단축키는 버튼의 title 로. */
const PATHS = {
  back: <path d="M15 5l-7 7 7 7" />,
  undo: <><path d="M9 14L4 9l5-5" /><path d="M4 9h10a6 6 0 010 12h-3" /></>,
  redo: <><path d="M15 14l5-5-5-5" /><path d="M20 9H10a6 6 0 000 12h3" /></>,
  move: <><path d="M12 3v18M3 12h18" /><path d="M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3" /></>,
  rotate: <><path d="M20 12a8 8 0 11-2.3-5.6" /><path d="M20 4v5h-5" /></>,
  scale: <><rect x="4" y="10" width="10" height="10" /><path d="M13 4h7v7M20 4l-8 8" /></>,
  fit: <><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" /><rect x="9" y="9" width="6" height="6" /></>,
  draw: <><path d="M4 20l4-1 11-11-3-3L5 16z" /><path d="M14 7l3 3" /></>,
  grid: <path d="M4 4h16v16H4zM4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16" />,
  axes: <><path d="M5 19V4M5 19h15M5 19l-3 3" /><path d="M3 6l2-2 2 2M18 17l2 2-2 2" /></>,
  wireframe: <><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" /><path d="M4 7.5l8 4.5 8-4.5M12 12v9" /></>,
  section: <><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" strokeDasharray="2 2" /><path d="M3 13l18-4" /></>,
  flip: <path d="M7 4v16M4 7l3-3 3 3M17 20V4M14 17l3 3 3-3" />,
  record: <circle cx="12" cy="12" r="6" fill="currentColor" stroke="none" />,
  stop: <rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor" stroke="none" />,
  camera: <><path d="M4 8h3l2-3h6l2 3h3v11H4z" /><circle cx="12" cy="13" r="3.5" /></>,
  panelLeft: <><rect x="3" y="4" width="18" height="16" rx="1.5" /><path d="M9 4v16" /></>,
  panelRight: <><rect x="3" y="4" width="18" height="16" rx="1.5" /><path d="M15 4v16" /></>,
  panelBottom: <><rect x="3" y="4" width="18" height="16" rx="1.5" /><path d="M3 14h18" /></>,
} as const;

export type EditorIconName = keyof typeof PATHS;

export function EditorIcon({ name, size = 18 }: { name: EditorIconName; size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {PATHS[name]}
    </svg>
  );
}

/** 아이콘만 있는 버튼(이름은 aria-label · title). active 는 켜짐 표시. */
export function IconButton({ icon, label, active, disabled, onClick, className = "" }: {
  icon: EditorIconName;
  label: string;
  active?: boolean;
  disabled?: boolean;
  onClick: () => void;
  className?: string;
}) {
  return (
    <button type="button" aria-label={label.split("\n")[0]} title={label} disabled={disabled} onClick={onClick}
      aria-pressed={active === undefined ? undefined : active}
      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded disabled:cursor-not-allowed disabled:opacity-30 ${active ? "bg-accent/25 text-ink ring-1 ring-accent" : "text-muted hover:bg-panel-2 hover:text-ink"} ${className}`}>
      <EditorIcon name={icon} />
    </button>
  );
}
