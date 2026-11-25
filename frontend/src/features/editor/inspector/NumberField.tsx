"use client";

import { useEffect, useState } from "react";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey, Params } from "@/i18n/messages";
import { formatNumber, parseFinite } from "@/lib/format";

/** 검사 결과: 글 열쇠 하나, 또는 자리 값이 있는 글. */
export type Problem = MessageKey | { key: MessageKey; params: Params };

interface Props {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  onCommit: (value: number) => void;
  check?: (value: number) => Problem | null;
}

/** 슬라이더 + 숫자 칸. 숫자 칸은 범위 밖 값도 받고, Enter · 칸을 벗어날 때 반영한다. */
export function NumberField({ label, value, min, max, step, onCommit, check }: Props) {
  const { t } = useI18n();
  const [text, setText] = useState(formatNumber(value, 8));
  const [error, setError] = useState<Problem | null>(null);

  useEffect(() => {
    setText(formatNumber(value, 8));
    setError(null);
  }, [value]);

  const commit = () => {
    const parsed = parseFinite(text);
    if (parsed === null) {
      setError("inspector.invalidNumber");
      return;
    }
    const problem = check?.(parsed) ?? null;
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    if (parsed !== value) onCommit(parsed);
  };

  const sliderMin = Math.min(min, value);
  const sliderMax = Math.max(max, value);
  const message = error === null ? null : typeof error === "string" ? t(error) : t(error.key, error.params);
  return (
    <div className="flex flex-col gap-0.5">
      <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_72px] items-center gap-2">
        <span className="truncate text-[11px] text-muted" title={label}>
          {label}
        </span>
        <input
          type="range"
          aria-label={label}
          min={sliderMin}
          max={sliderMax}
          step={step ?? (sliderMax - sliderMin) / 200}
          value={value}
          onChange={(e) => {
            const next = Number(e.target.value);
            if (!check?.(next)) onCommit(next);
          }}
        />
        <input
          aria-label={label}
          aria-invalid={Boolean(error)}
          inputMode="decimal"
          className={`num h-6 w-full rounded border bg-bg px-1 text-right text-[12px] ${error ? "border-err" : "border-line"}`}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Enter") commit();
            if (e.key === "Escape") {
              setText(formatNumber(value, 8));
              setError(null);
            }
          }}
        />
      </div>
      {message ? <span className="text-right text-[11px] text-err">{message}</span> : null}
    </div>
  );
}
