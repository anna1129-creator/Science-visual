"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useI18n } from "@/i18n/I18nProvider";
import { Button, TextInput } from "./ui";

/** 가운데 창. Esc 로 닫힌다. */
export function Modal({ title, onClose, children, wide = false }: { title: ReactNode; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const { t } = useI18n();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 p-4 sm:items-center" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        className={`flex max-h-[90vh] w-full flex-col rounded border border-line bg-panel shadow-xl ${wide ? "max-w-4xl" : "max-w-md"}`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <header className="flex h-10 shrink-0 items-center justify-between border-b border-line px-4">
          <h2 className="truncate text-[13px] font-semibold">{title}</h2>
          <Button variant="ghost" onClick={onClose} aria-label={t("common.close")}>
            ✕
          </Button>
        </header>
        <div className="min-h-0 overflow-auto p-4">{children}</div>
      </div>
    </div>
  );
}

/** 이름 하나 받는 창. */
export function PromptDialog({
  title,
  initial = "",
  confirmLabel,
  onConfirm,
  onClose,
  maxLength = 120,
}: {
  title: ReactNode;
  initial?: string;
  confirmLabel: string;
  onConfirm: (value: string) => void;
  onClose: () => void;
  maxLength?: number;
}) {
  const { t } = useI18n();
  const [value, setValue] = useState(initial);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.select(), []);
  const ok = value.trim().length > 0;
  return (
    <Modal title={title} onClose={onClose}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (ok) onConfirm(value.trim());
        }}
      >
        <TextInput ref={input} value={value} maxLength={maxLength} onChange={(e) => setValue(e.target.value)} autoFocus />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button variant="primary" type="submit" disabled={!ok}>
            {confirmLabel}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** 예 / 아니요 창. */
export function ConfirmDialog({
  message,
  confirmLabel,
  danger = false,
  onConfirm,
  onClose,
}: {
  message: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const { t } = useI18n();
  return (
    <Modal title={confirmLabel} onClose={onClose}>
      <p className="mb-4 text-[13px]">{message}</p>
      <div className="flex justify-end gap-2">
        <Button onClick={onClose} autoFocus>
          {t("common.cancel")}
        </Button>
        <Button variant={danger ? "danger" : "primary"} onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}
