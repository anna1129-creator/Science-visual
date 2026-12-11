"use client";

import { useRouter } from "next/navigation";
import { useI18n } from "@/i18n/I18nProvider";

/**
 * 빈 3D 장면의 시작 방법: 논문 PDF · 사진 · 빈 장면(도형 · 선 그리기). 논문이 없어도 무에서 시작할 수 있게.
 */
export function StartChooser({ projectId, onPhoto, onBlank, onText }: { projectId: number; onPhoto: () => void; onBlank: () => void; onText: () => void }) {
  const { t } = useI18n();
  const router = useRouter();
  const card = (icon: string, title: string, about: string, go: () => void) => (
    <button type="button" onClick={go} className="flex flex-col items-start gap-1 rounded border border-line bg-panel p-4 text-left hover:border-accent hover:bg-panel-2">
      <span className="text-[22px]" aria-hidden>{icon}</span>
      <span className="text-[13px] font-semibold">{title}</span>
      <span className="text-[11px] text-muted">{about}</span>
    </button>
  );
  return (
    <div className="absolute inset-0 z-10 flex items-center justify-center bg-bg/70 p-4">
      <div className="flex w-full max-w-3xl flex-col gap-3">
        <h2 className="text-center text-[15px] font-semibold">{t("start.title")}</h2>
        <div className="grid gap-3 md:grid-cols-4">
          {card("📄", t("start.paper"), t("start.paperAbout"), () => router.push(`/paper?project=${projectId}`))}
          {card("🖼", t("start.photo"), t("start.photoAbout"), onPhoto)}
          {card("✦", t("ft.startText"), t("ft.startTextAbout"), onText)}
          {card("✎", t("start.blank"), t("start.blankAbout"), onBlank)}
        </div>
      </div>
    </div>
  );
}
