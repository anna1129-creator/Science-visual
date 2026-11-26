"use client";

import { useRouter } from "next/navigation";
import { ModePicker } from "@/features/studios/ModePicker";
import { afterCreate } from "@/features/studios/modes";
import type { StudioMode } from "@/lib/api/types";
import Link from "next/link";
import { useRef, useState } from "react";
import { ConfirmDialog, PromptDialog } from "@/components/Dialog";
import { Button, Notice, Panel, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { projects } from "@/lib/api/endpoints";
import type { ProjectSummary } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/useAsync";

type Pending = { kind: "rename" | "duplicate" | "delete"; project: ProjectSummary } | null;

/** 프로젝트 목록 · 만들기 · 이름 바꾸기 · 복제 · 내보내기 · 가져오기 · 삭제. */
export function ProjectLibrary() {
  const { t, tError, locale } = useI18n();
  const router = useRouter();
  const list = useAsync(() => projects.list());
  const [name, setName] = useState("");
  const [mode, setMode] = useState<StudioMode>("animation");
  const [description, setDescription] = useState("");
  const [pending, setPending] = useState<Pending>(null);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const run = async (action: () => Promise<unknown>, done?: string) => {
    setError(null);
    setMessage(null);
    try {
      await action();
      if (done) setMessage(done);
      await list.reload();
    } catch (e) {
      setError(e);
    } finally {
      setPending(null);
    }
  };

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 p-4">
      <h1 className="text-lg font-semibold">{t("library.title")}</h1>
      <Panel title={t("library.new")} className="rounded border">
        <div className="px-3 pt-3">
          <ModePicker value={mode} onChange={setMode} />
        </div>
        <form
          className="flex flex-col gap-2 p-3 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              const project = await projects.create(name, description, mode);
              setName("");
              setDescription("");
              router.push(afterCreate(mode, project.id)); // 3D 애니메이션은 논문 넣기부터, 나머지는 편집기
            });
          }}
        >
          <TextInput value={name} maxLength={120} placeholder={t("library.namePlaceholder")} onChange={(e) => setName(e.target.value)} />
          <TextInput
            value={description}
            maxLength={2000}
            placeholder={t("library.descriptionPlaceholder")}
            onChange={(e) => setDescription(e.target.value)}
          />
          <Button variant="primary" type="submit" disabled={!name.trim()}>
            {t("common.create")}
          </Button>
          <Button onClick={() => fileInput.current?.click()}>{t("library.importButton")}</Button>
          <input
            ref={fileInput}
            type="file"
            accept=".zip,application/zip"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) {
                void run(async () => {
                  const project = await projects.importBundle(file);
                  setMessage(t("library.imported", { name: project.name }));
                });
              }
            }}
          />
        </form>
      </Panel>

      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {message ? <Notice tone="ok">{message}</Notice> : null}
      {list.error ? <Notice tone="error">{tError(list.error)}</Notice> : null}

      <div className="overflow-x-auto rounded border border-line bg-panel">
        <table className="w-full min-w-[640px] text-left text-[12px]">
          <thead className="border-b border-line text-[11px] text-muted">
            <tr>
              <th className="px-3 py-2 font-medium">{t("common.name")}</th>
              <th className="px-3 py-2 font-medium">{t("library.datasets")}</th>
              <th className="px-3 py-2 font-medium">{t("library.objects")}</th>
              <th className="px-3 py-2 font-medium">{t("common.updated")}</th>
              <th className="px-3 py-2 text-right font-medium">{t("common.actions")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {(list.data ?? []).map((p) => (
              <tr key={p.id}>
                <td className="px-3 py-2">
                  <Link href={`/projects/${p.id}`} className="font-medium hover:text-accent">
                    {p.name}
                  </Link>
                  {p.description ? <div className="truncate text-[11px] text-muted">{p.description}</div> : null}
                </td>
                <td className="num px-3 py-2">{p.dataset_count}</td>
                <td className="num px-3 py-2">{p.object_count}</td>
                <td className="num px-3 py-2 text-muted">{formatDate(p.updated_at, locale)}</td>
                <td className="px-3 py-2">
                  <div className="flex justify-end gap-1">
                    <Link href={`/projects/${p.id}`} className="inline-flex h-7 items-center rounded border border-line px-2 hover:border-muted">
                      {t("common.open")}
                    </Link>
                    <Button onClick={() => setPending({ kind: "rename", project: p })}>{t("common.rename")}</Button>
                    <Button onClick={() => setPending({ kind: "duplicate", project: p })}>{t("common.duplicate")}</Button>
                    <a href={projects.exportUrl(p.id)} className="inline-flex h-7 items-center rounded border border-line px-2 hover:border-muted">
                      {t("common.export")}
                    </a>
                    <Button variant="danger" onClick={() => setPending({ kind: "delete", project: p })}>
                      {t("common.delete")}
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.data && list.data.length === 0 ? <p className="p-4 text-muted">{t("library.empty")}</p> : null}
        {list.loading && !list.data ? <p className="p-4 text-muted">{t("common.loading")}</p> : null}
      </div>

      {pending?.kind === "rename" ? (
        <PromptDialog
          title={t("library.renamePrompt")}
          initial={pending.project.name}
          confirmLabel={t("common.rename")}
          onClose={() => setPending(null)}
          onConfirm={(value) => void run(() => projects.update(pending.project.id, { name: value }))}
        />
      ) : null}
      {pending?.kind === "duplicate" ? (
        <PromptDialog
          title={t("library.duplicatePrompt")}
          initial={t("library.copyName", { name: pending.project.name }).slice(0, 120)}
          confirmLabel={t("common.duplicate")}
          onClose={() => setPending(null)}
          onConfirm={(value) => void run(() => projects.duplicate(pending.project.id, value))}
        />
      ) : null}
      {pending?.kind === "delete" ? (
        <ConfirmDialog
          danger
          message={t("library.confirmDelete", { name: pending.project.name })}
          confirmLabel={t("common.delete")}
          onClose={() => setPending(null)}
          onConfirm={() => void run(() => projects.remove(pending.project.id))}
        />
      ) : null}
    </div>
  );
}
