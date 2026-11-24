"use client";

import type { ReactNode } from "react";
import { AppShell } from "@/features/shell/AppShell";
import { ThemeProvider } from "@/features/shell/ThemeProvider";
import { I18nProvider } from "@/i18n/I18nProvider";

/** 화면 전체에 깔리는 것들. */
export function Providers({ children }: { children: ReactNode }) {
  return (
    <ThemeProvider>
      <I18nProvider>
        <AppShell>{children}</AppShell>
      </I18nProvider>
    </ThemeProvider>
  );
}
