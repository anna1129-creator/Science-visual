"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { figures as figureApi, projects as projectApi } from "@/lib/api/endpoints";
import type { FigureInfo, ProjectSummary } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

/** 논문 그림 목록 · 새 그림. */
export function FigureList() {
  const { t, tError, locale } = useI18n();
  const router = useRouter();
  const [list, setList] = useState<FigureInfo[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState<number | null>(null);
  const [name, setName] = useState("Figure 1");
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    void figureApi.all().then(setList, setError);
    void projectApi.list().then((ps) => {
      setProjects(ps);
      setProjectId((current) => current ?? ps[0]?.id ?? null);
    }, setError);
  }, []);

  const create = async () => {
    if (!projectId) return;
    try {
      const figure = await figureApi.create(projectId, name.trim() || "Figure");
      router.push(`/figure/${figure.id}`);
    } catch (e) {
      setError(e);
    }
  };
  const names = Object.fromEntries(projects.map((p) => [p.id, p.name]));

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-3 p-4 text-[13px]">
      <h1 className="text-[16px] font-semibold">{t("nav.figure")}</h1>
      <p className="text-[12px] text-muted">{t("figure.intro")}</p>
      <div className="flex flex-wrap items-end gap-2 rounded border border-line bg-panel p-3">
        <Field label={t("figure.project")}>
          <Select value={projectId ?? ""} onChange={(e) => setProjectId(Number(e.target.value))}>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("common.name")}>
          <TextInput value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Button variant="primary" disabled={!projectId} onClick={() => void create()}>
          {t("figure.create")}
        </Button>
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {list.length === 0 ? <p className="text-muted">{t("figure.empty")}</p> : null}
      <ul className="divide-y divide-line rounded border border-line bg-panel">
        {list.map((f) => (
          <li key={f.id} className="flex items-center gap-2 px-3 py-2">
            <Link className="font-medium text-accent hover:underline" href={`/figure/${f.id}`}>
              {f.name}
            </Link>
            <span className="text-[11px] text-muted">{names[f.project_id] ?? `#${f.project_id}`}</span>
            <span className="num text-[11px] text-muted">
              {f.spec.width_mm} × {f.spec.height_mm} mm · {f.spec.rows} × {f.spec.cols}
            </span>
            <span className="num ml-auto text-[11px] text-muted">{formatDate(f.updated_at, locale)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
