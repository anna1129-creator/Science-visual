"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";
import { useEditor } from "@/features/editor/state/store";
import { Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { LOCALES, type Locale } from "@/i18n/messages";
import { activeKey, NAV_ITEMS } from "./nav";

/** 메뉴 줄. 주소의 ?mode= 만 바뀌어도(같은 /studio 안에서 메뉴 이동) 켜진 칸이 바로 바뀌게 useSearchParams 로 읽는다. */
function NavLinks({ urlMode, onPick }: { urlMode: string | null; onPick: () => void }) {
  const { t } = useI18n();
  const pathname = usePathname() ?? "/";
  const editorMode = useEditor((s) => s.scene.mode);
  const current = activeKey(pathname, pathname.startsWith("/studio") ? urlMode : editorMode);
  return (
    <>
      {NAV_ITEMS.filter((item) => item.href).map((item) => ( // 아직 없는 기능은 메뉴에 보이지 않게
        <Link
          key={item.key}
          href={item.href!}
          onClick={onPick}
          aria-current={current === item.key ? "page" : undefined}
          className={`rounded px-2 py-1.5 text-[12px] ${current === item.key ? "bg-accent/15 text-ink" : "text-muted hover:bg-panel-2 hover:text-ink"}`}
        >
          {t(item.label)}
        </Link>
      ))}
    </>
  );
}

function NavFromUrl({ onPick }: { onPick: () => void }) {
  const params = useSearchParams();
  return <NavLinks urlMode={params.get("mode")} onPick={onPick} />;
}

/** 왼쪽 메뉴 · 위 막대 · 본문. */
export function AppShell({ children }: { children: ReactNode }) {
  const { t, locale, setLocale } = useI18n();
  const [open, setOpen] = useState(false);
  const pathname = usePathname() ?? "/";

  // 그림 · 3D 편집기는 포토샵처럼 화면 전체를 쓴다(편집기 안에 돌아가는 링크가 있음)
  if (pathname.startsWith("/figure/image/") || /^\/projects\/\d+/.test(pathname)) return <div className="h-dvh overflow-hidden">{children}</div>;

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
          <Suspense fallback={<NavLinks urlMode={null} onPick={() => setOpen(false)} />}>
            <NavFromUrl onPick={() => setOpen(false)} />
          </Suspense>
        </nav>
        <main className="min-w-0 flex-1 overflow-auto">{children}</main>
      </div>
    </div>
  );
}
