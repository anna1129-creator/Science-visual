"use client";

import { useRef, useState } from "react";
import { ConfirmDialog } from "@/components/Dialog";
import { Badge, Button, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { datasets as datasetApi } from "@/lib/api/endpoints";
import type { Capabilities, Dataset } from "@/lib/api/types";
import { formatBytes } from "@/lib/format";
import { datasetObject } from "../state/defaults";
import { addObject, usesDataset } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { DatasetDetails } from "./DatasetDetails";

const STATUS_TONE = { processing: "info", ready: "ok", failed: "err", cancelled: "muted" } as const;

interface Props {
  projectId: number;
  datasets: Dataset[];
  capabilities: Capabilities | null;
  refresh: () => Promise<void>;
  addWhenReady: (id: number) => void;
}

/** 데이터 패널: 올리기 · 견본 · 목록 · 장면에 넣기 · 자세히 · 삭제. */
export function DataPanel({ projectId, datasets, capabilities, refresh, addWhenReady }: Props) {
  const { t, tError } = useI18n();
  const scene = useEditor((s) => s.scene);
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<unknown>(null);
  const [details, setDetails] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<Dataset | null>(null);
  const formats = capabilities?.formats ?? [];
  const supported = formats.filter((f) => f.implemented);
  const notYet = formats.filter((f) => !f.implemented);

  const run = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(e);
    }
    await refresh();
  };

  const addToScene = (dataset: Dataset) => {
    const obj = datasetObject(dataset);
    edit((s) => addObject(s, obj));
    select(obj.id);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-col gap-2 border-b border-line p-2">
        <div className="flex gap-1">
          <Button variant="primary" onClick={() => input.current?.click()}>
            {t("data.upload")}
          </Button>
          <Select
            aria-label={t("data.samples")}
            value=""
            onChange={(e) => {
              const name = e.target.value;
              if (name) void run(async () => addWhenReady((await datasetApi.sample(projectId, name)).dataset.id));
            }}
          >
            <option value="">{t("data.samples")}</option>
            {(capabilities?.samples ?? []).map((s) => (
              <option key={s.name} value={s.name}>
                {t(`sample.${s.name}` as MessageKey)}
              </option>
            ))}
          </Select>
        </div>
        <input
          ref={input}
          type="file"
          multiple
          className="hidden"
          accept={supported.map((f) => `.${f.ext}`).join(",")}
          onChange={(e) => {
            const files = [...(e.target.files ?? [])];
            e.target.value = "";
            void run(async () => {
              for (const file of files) addWhenReady((await datasetApi.upload(projectId, file)).dataset.id);
            });
          }}
        />
        <p className="text-[11px] text-muted">{t("data.formats", { formats: supported.map((f) => f.label) })}</p>
        <p className="text-[11px] text-muted/70">{t("data.notYet", { formats: notYet.map((f) => f.label) })}</p>
        <p className="text-[11px] text-muted/70">{t("data.sampleHint")}</p>
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      </div>
      {datasets.length === 0 ? <p className="p-3 text-[12px] text-muted">{t("data.empty")}</p> : null}
      <ul className="min-h-0 flex-1 divide-y divide-line overflow-auto">
        {datasets.map((d) => {
          const issues = d.report?.issues ?? [];
          const errors = issues.filter((i) => i.level === "error").length;
          const warnings = issues.filter((i) => i.level === "warning").length;
          const inScene = usesDataset(scene, d.id);
          return (
            <li key={d.id} className="flex flex-col gap-1 p-2 text-[12px]">
              <div className="flex items-center gap-1">
                <span className="min-w-0 flex-1 truncate font-medium" title={d.filename}>
                  {d.filename}
                </span>
                {d.is_sample ? <Badge tone="accent">{t("common.sample")}</Badge> : null}
                <Badge tone={STATUS_TONE[d.status]}>{t(`data.status.${d.status}` as MessageKey)}</Badge>
              </div>
              <div className="num text-[11px] text-muted">
                {d.format.toUpperCase()} · {formatBytes(d.size)}
                {d.report ? ` · ${t("data.issues", { errors, warnings })}` : ""}
              </div>
              <div className="flex flex-wrap gap-1">
                <Button onClick={() => setDetails(d.id)}>{t("common.details")}</Button>
                {d.status === "ready" && d.display && d.display.kind !== "none" ? (
                  <Button onClick={() => addToScene(d)}>{inScene ? `+ ${t("data.addToScene")}` : t("data.addToScene")}</Button>
                ) : null}
                {inScene ? <Badge tone="muted">{t("data.inScene")}</Badge> : null}
                <Button variant="danger" className="ml-auto" disabled={d.status === "processing"} onClick={() => setDeleting(d)}>
                  {t("common.delete")}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      {details !== null ? <DatasetDetails datasetId={details} onClose={() => setDetails(null)} onChanged={refresh} /> : null}
      {deleting ? (
        <ConfirmDialog
          danger
          message={t("data.confirmDelete", { name: deleting.filename })}
          confirmLabel={t("common.delete")}
          onClose={() => setDeleting(null)}
          onConfirm={() => {
            const target = deleting;
            setDeleting(null);
            void run(() => datasetApi.remove(target.id));
          }}
        />
      ) : null}
    </div>
  );
}
