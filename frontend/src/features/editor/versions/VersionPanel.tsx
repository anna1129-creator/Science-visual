"use client";

import { useState } from "react";
import { ConfirmDialog } from "@/components/Dialog";
import { Badge, Button, Notice, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { projects } from "@/lib/api/endpoints";
import type { VersionSummary } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/useAsync";
import { useEditor } from "../state/store";

/** 버전 기록: 저장 · 되돌리기(되돌리기 전 장면은 백업으로 남음). */
export function VersionPanel({ projectId, flush }: { projectId: number; flush: () => Promise<boolean> }) {
  const { t, tError, locale } = useI18n();
  const list = useAsync(() => projects.versions(projectId), [projectId]);
  const load = useEditor((s) => s.load);
  const [label, setLabel] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [restoring, setRestoring] = useState<VersionSummary | null>(null);

  const save = async () => {
    setError(null);
    if (!(await flush())) {
      setError(useEditor.getState().saveError);
      return;
    }
    try {
      await projects.saveVersion(projectId, label);
      setLabel("");
      await list.reload();
    } catch (e) {
      setError(e);
    }
  };

  const restore = async (version: VersionSummary) => {
    setRestoring(null);
    setError(null);
    try {
      await flush();
      load(await projects.restore(projectId, version.id));
      await list.reload();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="flex flex-col gap-2 p-2">
      <form
        className="flex gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <TextInput value={label} maxLength={120} placeholder={t("editor.versionLabel")} onChange={(e) => setLabel(e.target.value)} />
        <Button variant="primary" type="submit">
          {t("editor.saveVersion")}
        </Button>
      </form>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {list.data && list.data.length === 0 ? <p className="text-[12px] text-muted">{t("versions.empty")}</p> : null}
      <ul className="divide-y divide-line">
        {(list.data ?? []).map((v) => (
          <li key={v.id} className="flex items-center gap-2 py-1.5 text-[12px]">
            <span className="num w-8 text-muted">v{v.number}</span>
            <div className="flex min-w-0 flex-1 flex-col">
              <span className="truncate">
                <Badge>{t(`versions.kind.${v.kind}` as MessageKey)}</Badge> {v.label}
              </span>
              <span className="num text-[11px] text-muted">
                {formatDate(v.created_at, locale)} · {t("versions.objects", { count: v.object_count })}
              </span>
            </div>
            <Button onClick={() => setRestoring(v)}>{t("versions.restore")}</Button>
          </li>
        ))}
      </ul>
      {restoring ? (
        <ConfirmDialog
          message={t("versions.confirmRestore", { number: restoring.number })}
          confirmLabel={t("versions.restore")}
          onClose={() => setRestoring(null)}
          onConfirm={() => void restore(restoring)}
        />
      ) : null}
    </div>
  );
}
