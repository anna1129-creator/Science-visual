"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { LOCALES, type Locale } from "@/i18n/messages";
import { activeKey, MAIN_TABS, SIDE_LINKS } from "./nav";
import { VideoWays } from "./VideoWays";

/** 위 막대(영상 · 이미지 두 칸 + 같이 쓰는 것들) · 본문. */
export function AppShell({ children }: { children: ReactNode }) {
  const { t, locale, setLocale } = useI18n();
  const pathname = usePathname() ?? "/";

  // 그림 · 3D 편집기는 포토샵처럼 화면 전체를 쓴다(편집기 안에 돌아가는 링크가 있음)
  if (pathname.startsWith("/figure/image/") || /^\/projects\/\d+/.test(pathname)) return <div className="h-dvh overflow-hidden">{children}</div>;

  const current = activeKey(pathname);
  return (
    <div className="flex h-dvh flex-col">
      <header className="flex min-h-12 shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-line bg-panel px-3 py-1">
        <Link href="/" className="text-[13px] font-semibold tracking-wide">SCIENCE VISUAL STUDIO</Link>
        <nav aria-label={t("nav.menu")} className="flex gap-1">
          {MAIN_TABS.map((item) => (
            <Link key={item.key} href={item.href} aria-current={current === item.key ? "page" : undefined}
              className={`rounded px-5 py-1.5 text-[14px] font-semibold ${current === item.key ? "bg-accent text-accent-ink" : "text-muted hover:bg-panel-2 hover:text-ink"}`}>
              {t(item.label)}
            </Link>
          ))}
        </nav>
        <nav aria-label={t("nav.side")} className="ml-auto flex flex-wrap gap-x-3 gap-y-1">
          {SIDE_LINKS.map((item) => (
            <Link key={item.key} href={item.href} aria-current={current === item.key ? "page" : undefined}
              className={`text-[12px] ${current === item.key ? "text-ink underline underline-offset-4" : "text-muted hover:text-ink"}`}>
              {t(item.label)}
            </Link>
          ))}
        </nav>
        <div className="w-28">
          <Select aria-label={t("settings.language")} value={locale} onChange={(e) => setLocale(e.target.value as Locale)}>
            {LOCALES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </Select>
        </div>
      </header>
      {current === "video" ? <Suspense fallback={null}><VideoWays /></Suspense> : null}
      <main className="min-h-0 min-w-0 flex-1 overflow-auto">{children}</main>
    </div>
  );
}
