"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useI18n } from "@/i18n/I18nProvider";

/** 데이터 시각화 스튜디오: 마지막에 연 프로젝트로, 없으면 고르라고 안내. */
export default function Page() {
  const { t } = useI18n();
  const router = useRouter();
  const [none, setNone] = useState(false);

  useEffect(() => {
    let last: string | null = null;
    try {
      last = window.localStorage.getItem("svs.lastProject");
    } catch {
      last = null;
    }
    if (last && /^\d+$/.test(last)) router.replace(`/projects/${last}${window.location.search}`);
    else setNone(true);
  }, [router]);

  if (!none) return <p className="p-4 text-muted">{t("common.loading")}</p>;
  return (
    <div className="p-4">
      <p className="mb-2">{t("editor.chooseProject")}</p>
      <Link href="/projects" className="text-accent hover:underline">
        {t("dashboard.openLibrary")}
      </Link>
    </div>
  );
}
