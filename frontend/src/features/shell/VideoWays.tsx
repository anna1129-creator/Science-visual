"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { MODE_ACCENT } from "@/features/studios/modes";
import { useI18n } from "@/i18n/I18nProvider";
import { isWay, LAST_WAY, VIDEO_WAYS, wayHref } from "./nav";

/** 영상 칸 안: 무엇으로 만들지 고르는 줄(논문 · 3D 애니메이션 · 분자 · 데이터 · 시뮬레이션). */
export function VideoWays() {
  const { t } = useI18n();
  const pathname = usePathname() ?? "/";
  const mode = useSearchParams().get("mode");
  const now = pathname.startsWith("/paper") ? "paper" : mode;
  useEffect(() => {
    try {
      if (isWay(now)) window.localStorage.setItem(LAST_WAY, now);
    } catch {
      /* 기억 못 해도 쓸 수 있다 */
    }
  }, [now]);
  return (
    <nav aria-label={t("nav.videoWays")} className="flex shrink-0 items-center gap-1.5 overflow-x-auto border-b border-line bg-panel px-3 py-1.5 text-[12px]">
      {VIDEO_WAYS.map((way) => (
        <Link key={way} href={wayHref(way)} aria-current={now === way ? "page" : undefined}
          className={`flex shrink-0 items-center gap-1.5 rounded border px-2.5 py-1 ${now === way ? "border-accent bg-accent/15 font-medium text-ink" : "border-line text-muted hover:text-ink"}`}>
          <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: way === "paper" ? "#8b949e" : MODE_ACCENT[way] }} />
          {t(way === "paper" ? "nav.fromPaper" : `studio.${way}`)}
        </Link>
      ))}
    </nav>
  );
}
