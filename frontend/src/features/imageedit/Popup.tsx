"use client";

import { useState, type ReactNode } from "react";

/** 단추 아래에 여는 작은 창. 옵션 막대는 넘치면 잘리므로 화면 좌표(fixed)로 띄운다. 바깥을 누르면 닫힌다. */
export function Popup({ button, title, label, className, buttonClass, children }: {
  button: ReactNode;
  title: string;
  label?: string;
  className: string;
  buttonClass: string;
  children: (close: () => void) => ReactNode;
}) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const close = () => setAt(null);
  return (
    <>
      <button type="button" title={title} aria-label={label} aria-expanded={at !== null} className={buttonClass} onMouseDown={(e) => e.preventDefault()}
        onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); setAt(at ? null : { x: Math.max(4, Math.min(r.left, window.innerWidth - 270)), y: r.bottom + 3 }); }}>{button}</button>
      {at ? (
        <>
          <span className="fixed inset-0 z-30" onMouseDown={(e) => e.preventDefault()} onClick={close} />
          <span className={`fixed z-40 rounded border border-line bg-panel shadow-lg ${className}`} style={{ left: at.x, top: at.y }}>{children(close)}</span>
        </>
      ) : null}
    </>
  );
}
