"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Button, Notice, Panel, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { projects } from "@/lib/api/endpoints";
import type { ProjectSummary, StudioMode } from "@/lib/api/types";
import { afterCreate, isMode, lastProjectKey, MODE_ACCENT } from "@/features/studios/modes";

/**
 * 스튜디오 첫 화면(?mode=animation · dataviz · simulation): 그 모드 프로젝트만 보여 주고, 이어서 하기 · 새로 만들기.
 * mode 가 없으면 예전처럼 마지막에 연 프로젝트로.
 */
export default function Page() {
  return (
    <Suspense fallback={null}>
      <StudioHome />
    </Suspense>
  );
}

/** 주소의 ?mode= 가 바뀌면(메뉴에서 다른 스튜디오를 누르면) 새로 고침 없이 바로 그 모드 화면으로. */
function StudioHome() {
  const { t, tError } = useI18n();
  const router = useRouter();
  const wanted = useSearchParams().get("mode");
  const [mode, setMode] = useState<StudioMode | null | undefined>(undefined);
  const [list, setList] = useState<ProjectSummary[] | null>(null);
  const [last, setLast] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setList(null);
    setName("");
    setError(null);
    if (!isMode(wanted)) {
      let id: string | null = null;
      try {
        id = window.localStorage.getItem("svs.lastProject");
      } catch {
        id = null;
      }
      if (id && /^\d+$/.test(id)) router.replace(`/projects/${id}${window.location.search}`);
      setMode(null);
      return;
    }
    setMode(wanted);
    try {
      const id = window.localStorage.getItem(lastProjectKey(wanted));
      setLast(id && /^\d+$/.test(id) ? Number(id) : null);
    } catch {
      setLast(null);
    }
    projects.list().then((all) => setList(all.filter((p) => p.mode === wanted)), setError);
  }, [router, wanted]);

  if (mode === undefined) return <p className="p-4 text-muted">{t("common.loading")}</p>;
  if (mode === null) {
    return (
      <div className="p-4">
        <p className="mb-2">{t("editor.chooseProject")}</p>
        <Link href="/projects" className="text-accent hover:underline">
          {t("dashboard.openLibrary")}
        </Link>
      </div>
    );
  }
  const lastProject = list?.find((p) => p.id === last) ?? null;
  const create = async () => {
    setError(null);
    try {
      const project = await projects.create(name, "", mode);
      router.push(afterCreate(mode, project.id));
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4 p-4 text-[12px]">
      <div className="border-l-4 pl-3" style={{ borderColor: MODE_ACCENT[mode] }}>
        <h1 className="text-[18px] font-semibold">{t(`studio.${mode}`)}</h1>
        <p className="text-muted">{t(`studio.${mode}About`)}</p>
      </div>
      {lastProject ? (
        <Link href={`/projects/${lastProject.id}`} className="self-start rounded border border-line px-3 py-2 hover:bg-panel-2">
          {t("studio.continue", { name: lastProject.name })}
        </Link>
      ) : null}
      <Panel title={t("studio.new")} className="rounded border">
        <form
          className="flex gap-2 p-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) void create();
          }}
        >
          <TextInput value={name} maxLength={120} placeholder={t("library.namePlaceholder")} onChange={(e) => setName(e.target.value)} />
          <Button variant="primary" type="submit" disabled={!name.trim()}>
            {t("common.create")}
          </Button>
        </form>
      </Panel>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      <Panel title={t("studio.projects")} className="rounded border">
        <ul className="divide-y divide-line p-2">
          {list && list.length === 0 ? <li className="p-2 text-muted">{t("studio.none")}</li> : null}
          {(list ?? []).map((p) => (
            <li key={p.id} className="flex items-center justify-between gap-2 p-2">
              <Link href={`/projects/${p.id}`} className="min-w-0 truncate font-medium hover:text-accent">
                {p.name}
              </Link>
              <span className="num shrink-0 text-[11px] text-muted">{t("studio.objects", { count: p.object_count })}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
