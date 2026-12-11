"use client";

import type { ReactNode } from "react";

export function Section({ title, children, right }: { title: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="border-b border-line px-3 py-2">
      <div className="mb-1 flex items-center gap-1 text-[12px] font-semibold">{title}<span className="ml-auto font-normal">{right}</span></div>
      <div className="flex flex-col gap-1.5">{children}</div>
    </section>
  );
}

export function Slider({ label, value, min, max, step = 1, onLive, onDone }: { label: string; value: number; min: number; max: number; step?: number; onLive: (v: number) => void; onDone: () => void }) {
  return (
    <label className="flex items-center gap-2 text-[11px]">
      <span className="w-14 shrink-0 text-muted">{label}</span>
      <input type="range" className="min-w-0 flex-1" min={min} max={max} step={step} value={value}
        onChange={(e) => onLive(Number(e.target.value))} onPointerUp={onDone} onKeyUp={onDone} onBlur={onDone} />
      <span className="num w-9 text-right">{value}</span>
    </label>
  );
}

/** 밝기 히스토그램(로그 높이) + 레벨 검은 점 · 흰 점 표시. */
export function Histogram({ data, black, white }: { data: Uint32Array; black: number; white: number }) {
  const max = Math.log1p(data.reduce((m, v) => Math.max(m, v), 0));
  const path = Array.from(data, (v, i) => `M${i + 0.5},64V${(64 - (Math.log1p(v) / (max || 1)) * 62).toFixed(1)}`).join("");
  return (
    <svg viewBox="0 0 256 64" className="h-16 w-full rounded border border-line bg-panel-2" preserveAspectRatio="none" aria-hidden>
      <path d={path} stroke="currentColor" className="text-muted" strokeWidth={1} />
      <line x1={black} x2={black} y1={0} y2={64} stroke="#4fb3ff" strokeWidth={1.5} />
      <line x1={white} x2={white} y1={0} y2={64} stroke="#f2a65a" strokeWidth={1.5} />
    </svg>
  );
}
