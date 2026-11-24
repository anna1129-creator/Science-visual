"use client";

import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { useI18n } from "@/i18n/I18nProvider";

const EditorPage = dynamic(() => import("@/features/editor/EditorPage").then((m) => m.EditorPage), { ssr: false });

/** 주소의 번호로 편집기 열기. 3D 는 브라우저에서만 그린다. */
export function EditorRoute() {
  const { t } = useI18n();
  const params = useParams<{ id: string }>();
  const id = Number(params?.id);
  if (!Number.isInteger(id) || id < 1) return <p className="p-4 text-muted">{t("error.project_not_found")}</p>;
  return <EditorPage projectId={id} />;
}
