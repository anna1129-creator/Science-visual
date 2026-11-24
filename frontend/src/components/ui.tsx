"use client";

import type { ButtonHTMLAttributes, ComponentProps, ReactNode, SelectHTMLAttributes } from "react";

type Variant = "default" | "primary" | "danger" | "ghost";

const VARIANTS: Record<Variant, string> = {
  default: "border-line bg-panel-2 text-ink hover:border-muted",
  primary: "border-accent bg-accent text-accent-ink hover:opacity-90",
  danger: "border-err/60 bg-transparent text-err hover:bg-err/10",
  ghost: "border-transparent bg-transparent text-muted hover:text-ink hover:bg-panel-2",
};

/** 버튼. */
export function Button({
  variant = "default",
  active = false,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; active?: boolean }) {
  return (
    <button
      type="button"
      className={`inline-flex h-7 items-center gap-1 rounded border px-2 text-[12px] whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-40 ${
        active ? "border-accent bg-accent/15 text-ink" : VARIANTS[variant]
      } ${className}`}
      {...props}
    />
  );
}

/** 글 입력. */
export function TextInput({ className = "", ...props }: ComponentProps<"input">) {
  return (
    <input
      className={`h-7 w-full min-w-0 rounded border border-line bg-bg px-2 text-[12px] text-ink placeholder:text-muted ${className}`}
      {...props}
    />
  );
}

/** 고르기. */
export function Select({ className = "", ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={`h-7 w-full min-w-0 rounded border border-line bg-bg px-1 text-[12px] text-ink ${className}`} {...props} />
  );
}

/** 이름표가 붙은 칸. */
export function Field({ label, children, hint }: { label: ReactNode; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[11px] text-muted">{label}</span>
      {children}
      {hint ? <span className="text-[11px] text-muted">{hint}</span> : null}
    </label>
  );
}

/** 켜고 끄기. */
export function Toggle({ label, checked, onChange, disabled }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className={`flex items-center gap-2 text-[12px] ${disabled ? "opacity-50" : ""}`}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

/** 제목이 있는 패널. */
export function Panel({ title, actions, children, className = "" }: { title: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`flex min-h-0 flex-col border-line bg-panel ${className}`}>
      <header className="flex h-8 shrink-0 items-center justify-between gap-2 border-b border-line px-3">
        <h2 className="truncate text-[11px] font-semibold tracking-wide text-muted uppercase">{title}</h2>
        <div className="flex items-center gap-1">{actions}</div>
      </header>
      <div className="min-h-0 flex-1 overflow-auto">{children}</div>
    </section>
  );
}

const TONES = {
  error: "border-err/50 bg-err/10 text-err",
  warning: "border-warn/50 bg-warn/10 text-warn",
  info: "border-info/40 bg-info/10 text-ink",
  ok: "border-ok/40 bg-ok/10 text-ink",
};
const MARKS = { error: "✕", warning: "!", info: "i", ok: "✓" };

/** 알림 상자. 색만이 아니라 표시 글자도 붙인다. */
export function Notice({ tone, children, action }: { tone: keyof typeof TONES; children: ReactNode; action?: ReactNode }) {
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`flex items-start gap-2 rounded border px-2 py-1.5 text-[12px] ${TONES[tone]}`}>
      <span aria-hidden className="mt-px w-3 shrink-0 text-center font-bold">
        {MARKS[tone]}
      </span>
      <div className="min-w-0 flex-1 text-ink">{children}</div>
      {action}
    </div>
  );
}

/** 작은 표시. */
export function Badge({ tone = "muted", children }: { tone?: "muted" | "ok" | "warn" | "err" | "info" | "accent"; children: ReactNode }) {
  const colors = {
    muted: "border-line text-muted",
    ok: "border-ok/50 text-ok",
    warn: "border-warn/50 text-warn",
    err: "border-err/50 text-err",
    info: "border-info/50 text-info",
    accent: "border-accent/60 text-accent",
  };
  return <span className={`inline-flex h-5 items-center rounded border px-1.5 text-[11px] whitespace-nowrap ${colors[tone]}`}>{children}</span>;
}

/** 진행 막대(실제 진행률). */
export function Progress({ value, label }: { value: number; label: string }) {
  return (
    <div className="flex items-center gap-2" aria-label={label}>
      <div className="h-1.5 w-full overflow-hidden rounded bg-panel-2" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value * 100)}>
        <div className="h-full bg-accent transition-[width]" style={{ width: `${Math.round(value * 100)}%` }} />
      </div>
      <span className="num shrink-0 text-[11px] text-muted">{label}</span>
    </div>
  );
}

/** 키 · 값 표. */
export function KeyValues({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(90px,auto)_1fr] gap-x-3 gap-y-1 text-[12px]">
      {rows.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="min-w-0 break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
