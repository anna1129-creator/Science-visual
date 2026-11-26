"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useEditor } from "@/features/editor/state/store";
import { Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { LOCALES, type Locale } from "@/i18n/messages";
import { activeKey, NAV_ITEMS } from "./nav";

/** 왼쪽 메뉴 · 위 막대 · 본문. */
export function AppShell({ children }: { children: ReactNode }) {
  const { t, locale, setLocale } = useI18n();
  const pathname = usePathname() ?? "/";
  const editorMode = useEditor((s) => s.scene.mode);
  const [urlMode, setUrlMode] = useState<string | null>(null);
  useEffect(() => {
    setUrlMode(new URLSearchParams(window.location.search).get("mode"));
  }, [pathname]);
  const current = activeKey(pathname, pathname.startsWith("/studio") ? urlMode : editorMode);
  const [open, setOpen] = useState(false);

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex h-10 shrink-0 items-center gap-3 border-b border-line bg-panel px-3">
        <button className="rounded px-1 text-muted hover:text-ink md:hidden" aria-label={t("nav.menu")} onClick={() => setOpen((v) => !v)}>
          ☰
        </button>
        <Link href="/" className="flex items-baseline gap-2">
          <span className="text-[13px] font-semibold tracking-wide">SCIENCE VISUAL STUDIO</span>
          <span className="hidden text-[11px] text-muted lg:inline">{t("app.tagline")}</span>
        </Link>
        <div className="ml-auto w-32">
          <Select aria-label={t("settings.language")} value={locale} onChange={(e) => setLocale(e.target.value as Locale)}>
            {LOCALES.map((l) => (
              <option key={l.code} value={l.code}>
                {l.label}
              </option>
            ))}
          </Select>
        </div>
      </header>
      <div className="flex min-h-0 flex-1">
        <nav
          className={`${open ? "flex" : "hidden"} absolute inset-y-10 left-0 z-40 w-60 flex-col gap-0.5 border-r border-line bg-panel p-2 md:static md:flex`}
          aria-label={t("nav.menu")}
        >
          {NAV_ITEMS.filter((item) => item.href).map((item) => // 아직 없는 기능은 메뉴에 보이지 않게
            item.href ? (
              <Link
                key={item.key}
                href={item.href}
                onClick={() => setOpen(false)}
                aria-current={current === item.key ? "page" : undefined}
                className={`rounded px-2 py-1.5 text-[12px] ${current === item.key ? "bg-accent/15 text-ink" : "text-muted hover:bg-panel-2 hover:text-ink"}`}
              >
                {t(item.label)}
              </Link>
            ) : (
              <span
                key={item.key}
                aria-disabled="true"
                title={t("nav.notAvailable")}
                className="flex items-center justify-between gap-2 rounded px-2 py-1.5 text-[12px] text-muted/60"
              >
                <span className="truncate">{t(item.label)}</span>
                <span className="shrink-0 rounded border border-line px-1 text-[10px]">
                  {item.phase ? t("nav.phase", { phase: item.phase }) : t("nav.planned")}
                </span>
              </span>
            ),
          )}
        </nav>
        <main className="min-w-0 flex-1 overflow-auto">{children}</main>
      </div>
    </div>
  );
}
