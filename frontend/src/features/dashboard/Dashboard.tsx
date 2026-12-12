"use client";

import { ModePicker } from "@/features/studios/ModePicker";
import { afterCreate, MODE_ACCENT } from "@/features/studios/modes";
import type { StudioMode } from "@/lib/api/types";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Badge, Button, Notice, Panel, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { projects, system } from "@/lib/api/endpoints";
import { formatCount, formatDate } from "@/lib/format";
import { useAsync } from "@/lib/useAsync";

function Stat({ label, value, tone }: { label: string; value: string; tone?: "ok" | "err" }) {
  return (
    <div className="rounded border border-line bg-panel p-3">
      <div className="text-[11px] text-muted">{label}</div>
      <div className={`num mt-1 text-xl font-semibold ${tone === "err" ? "text-err" : ""}`}>{value}</div>
    </div>
  );
}

/** 대시보드: 서버 상태 · 최근 프로젝트 · 되는 기능과 아직 없는 기능. */
export function Dashboard() {
  const { t, tError, locale } = useI18n();
  const router = useRouter();
  const health = useAsync(() => system.health());
  const caps = useAsync(() => system.capabilities());
  const list = useAsync(() => projects.list());
  const [name, setName] = useState("");
  const [mode, setMode] = useState<StudioMode>("animation");
  const [createError, setCreateError] = useState<unknown>(null);

  const all = list.data ?? [];
  const datasets = all.reduce((sum, p) => sum + p.dataset_count, 0);
  const features = Object.entries(caps.data?.features ?? {});

  const create = async () => {
    try {
      const project = await projects.create(name, "", mode);
      router.push(afterCreate(mode, project.id)); // 3D 애니메이션은 논문 넣기부터, 나머지는 편집기
    } catch (e) {
      setCreateError(e);
    }
  };

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 p-4">
      <h1 className="text-lg font-semibold">{t("dashboard.title")}</h1>
      {health.error ? <Notice tone="error">{tError(health.error)}</Notice> : null}
      <section className="flex flex-wrap items-center gap-3 rounded border border-accent/60 bg-panel p-4">
        <div className="min-w-0 flex-1 basis-80">
          <h2 className="text-[14px] font-semibold">{t("dashboard.figureTitle")}</h2>
          <p className="mt-0.5 text-[12px] text-muted">{t("dashboard.figureHelp")}</p>
        </div>
        <Link href="/figure" className="inline-flex h-8 items-center rounded border border-accent bg-accent px-3 text-[13px] text-accent-ink hover:opacity-90">{t("dashboard.figureOpen")}</Link>
      </section>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label={t("dashboard.projects")} value={list.data ? formatCount(all.length) : "—"} />
        <Stat label={t("dashboard.datasets")} value={list.data ? formatCount(datasets) : "—"} />
        <Stat label={t("dashboard.runningJobs")} value={health.data ? String(health.data.running_jobs) : "—"} />
        <Stat
          label={t("dashboard.server")}
          value={health.data ? t("dashboard.serverOk") : health.error ? t("dashboard.serverDown") : "—"}
          tone={health.error ? "err" : undefined}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <Panel
          title={t("dashboard.recent")}
          className="rounded border"
          actions={
            <Link href="/projects" className="text-[12px] text-accent hover:underline">
              {t("dashboard.openLibrary")}
            </Link>
          }
        >
          <div className="flex flex-col gap-3 p-3">
            <ModePicker value={mode} onChange={setMode} />
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (name.trim()) void create();
              }}
            >
              <TextInput value={name} maxLength={120} placeholder={t("library.namePlaceholder")} onChange={(e) => setName(e.target.value)} />
              <Button variant="primary" type="submit" disabled={!name.trim()}>
                {t("dashboard.newProject")}
              </Button>
            </form>
            {createError ? <Notice tone="error">{tError(createError)}</Notice> : null}
            {list.data && all.length === 0 ? <p className="text-muted">{t("dashboard.noProjects")}</p> : null}
            <ul className="divide-y divide-line">
              {all.slice(0, 6).map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-3 py-2">
                  <Link href={`/projects/${p.id}`} className="flex min-w-0 items-center gap-1.5 truncate font-medium hover:text-accent">
                    {p.mode ? <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: MODE_ACCENT[p.mode] }} title={t(`studio.${p.mode}`)} /> : null}
                    {p.name}
                  </Link>
                  <span className="num shrink-0 text-[11px] text-muted">
                    {t("library.datasets")} {p.dataset_count} · {formatDate(p.updated_at, locale)}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </Panel>

        <Panel title={t("dashboard.server")} className="rounded border">
          <div className="flex flex-col gap-2 p-3 text-[12px]">
            {health.data ? (
              <>
                <Row k={t("dashboard.database")} v={health.data.database} />
                <Row k={t("dashboard.storage")} v={health.data.storage} />
                <Row k={t("dashboard.jobRunner")} v={health.data.job_runner} />
                <Row
                  k={t("dashboard.libraries")}
                  v={Object.entries(health.data.libraries)
                    .map(([n, ver]) => `${n} ${ver}`)
                    .join(" · ")}
                />
                {health.data.database === "sqlite" ? <p className="text-[11px] text-muted">{t("dashboard.sqliteNote")}</p> : null}
              </>
            ) : (
              <span className="text-muted">{health.loading ? t("common.loading") : t("dashboard.serverDown")}</span>
            )}
          </div>
        </Panel>
      </div>

      <div className="grid gap-4">
        <FeatureList title={t("dashboard.available")} items={features.filter(([, f]) => f.implemented)} tone="ok" />
      </div>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-muted">{k}</span>
      <span className="num text-right">{v}</span>
    </div>
  );
}

function FeatureList({ title, items, tone }: { title: string; items: [string, { phase: number | null }][]; tone: "ok" | "muted" }) {
  const { t } = useI18n();
  return (
    <Panel title={title} className="rounded border">
      <ul className="flex flex-col gap-1 p-3">
        {items.map(([key, f]) => (
          <li key={key} className="flex items-center justify-between gap-2">
            <span className={tone === "ok" ? "" : "text-muted"}>{t(`feature.${key}` as MessageKey)}</span>
            {tone === "ok" ? <Badge tone="ok">✓</Badge> : <Badge>{f.phase ? t("nav.phase", { phase: f.phase }) : t("nav.planned")}</Badge>}
          </li>
        ))}
      </ul>
    </Panel>
  );
}
