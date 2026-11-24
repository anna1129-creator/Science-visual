"use client";

import { useEffect, useState } from "react";
import { Modal } from "@/components/Dialog";
import { Badge, Button, KeyValues, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { datasets as datasetApi } from "@/lib/api/endpoints";
import type { Dataset, DatasetEvent, Preview, StepStatus } from "@/lib/api/types";
import { formatBytes, formatCount, formatDate, formatNumber } from "@/lib/format";
import { MappingEditor } from "./MappingEditor";
import { UnitsEditor } from "./UnitsEditor";

const STEP_KEYS = ["file", "structure", "variables", "units", "time", "preview"] as const;
const STEP_MARK: Record<StepStatus, string> = { ok: "✓", warning: "!", error: "✕", pending: "·" };
const STEP_TONE = { ok: "ok", warning: "warn", error: "err", pending: "muted" } as const;
const LEVEL_TONE = { error: "error", warning: "warning", info: "info" } as const;

function Heading({ children }: { children: string }) {
  return <h3 className="mt-4 mb-2 text-[11px] font-semibold tracking-wide text-muted uppercase first:mt-0">{children}</h3>;
}

/** 데이터셋 자세히: 검증 단계 · 결과 · 변수와 단위 · 좌표 · 시간 · 표시 · 미리보기 · 이력. */
export function DatasetDetails({ datasetId, onClose, onChanged }: { datasetId: number; onClose: () => void; onChanged: () => Promise<void> }) {
  const { t, tCode, tError, locale } = useI18n();
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [events, setEvents] = useState<DatasetEvent[]>([]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = async () => {
    try {
      const d = await datasetApi.get(datasetId);
      setDataset(d);
      setEvents(await datasetApi.events(datasetId));
      setPreview(d.format === "csv" && d.meta ? await datasetApi.preview(datasetId) : null);
      setError(null);
    } catch (e) {
      setError(e);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datasetId]);

  useEffect(() => {
    if (dataset?.status !== "processing") return;
    const timer = window.setInterval(() => void load(), 1000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataset?.status]);

  const changed = async (next?: Dataset) => {
    if (next) setDataset(next);
    await load();
    await onChanged();
  };

  const meta = dataset?.meta;
  const display = dataset?.display;
  const sample = events.find((e) => e.kind === "sample_generated");

  return (
    <Modal title={dataset ? `${t("report.title")} · ${dataset.filename}` : t("report.title")} onClose={onClose} wide>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {!dataset ? <p className="text-muted">{t("common.loading")}</p> : null}
      {dataset ? (
        <div className="flex flex-col text-[12px]">
          {sample ? <Notice tone="info">{t("report.sample", { formula: String(sample.detail.formula ?? "") })}</Notice> : null}
          <Heading>{t("report.file")}</Heading>
          <KeyValues
            rows={[
              [t("common.name"), dataset.filename],
              [t("report.size"), formatBytes(dataset.size)],
              [t("report.sha256"), <code key="sha" className="text-[11px] break-all">{dataset.sha256}</code>],
              [t("common.status"), t(`data.status.${dataset.status}` as MessageKey)],
            ]}
          />
          <a className="mt-2 self-start text-accent hover:underline" href={datasetApi.originalUrl(dataset.id)}>
            {t("report.downloadOriginal")}
          </a>

          <Heading>{t("report.steps")}</Heading>
          <ol className="grid grid-cols-2 gap-1 sm:grid-cols-3">
            {STEP_KEYS.map((key, i) => {
              const status = (dataset.report?.steps[key] ?? "pending") as StepStatus;
              return (
                <li key={key} className="flex items-center gap-2 rounded border border-line px-2 py-1">
                  <span className="num text-muted">{i + 1}</span>
                  <span className="flex-1">{t(`step.${key}` as MessageKey)}</span>
                  <Badge tone={STEP_TONE[status]}>
                    {STEP_MARK[status]} {t(`stepStatus.${status}` as MessageKey)}
                  </Badge>
                </li>
              );
            })}
          </ol>

          <Heading>{t("report.issues")}</Heading>
          <div className="flex flex-col gap-1">
            {(dataset.report?.issues ?? []).length === 0 ? <p className="text-muted">{t("report.noIssues")}</p> : null}
            {(dataset.report?.issues ?? []).map((issue, i) => (
              <Notice key={i} tone={LEVEL_TONE[issue.level]}>
                <span className="font-medium">{t(`level.${issue.level}` as MessageKey)}</span> · {tCode("issue", issue.code, issue.params)}
              </Notice>
            ))}
          </div>

          {meta ? (
            <>
              <Heading>{t("report.variables")}</Heading>
              <KeyValues
                rows={[
                  ...(meta.vtk_type ? [[t("report.vtkType"), meta.vtk_type] as [string, string]] : []),
                  ...(meta.row_count !== undefined ? [[t("report.rows"), formatCount(meta.row_count)] as [string, string]] : []),
                  [t("report.points"), formatCount(meta.n_points)],
                  ...(meta.n_cells !== undefined ? [[t("report.cells"), formatCount(meta.n_cells)] as [string, string]] : []),
                  ...(meta.cell_types && Object.keys(meta.cell_types).length
                    ? [[t("report.cellTypes"), Object.entries(meta.cell_types).map(([k, v]) => `${k} ${formatCount(v)}`).join(" · ")] as [string, string]]
                    : []),
                  ...(meta.encoding ? [[t("report.encoding"), meta.encoding] as [string, string]] : []),
                  ...(meta.delimiter ? [[t("report.delimiter"), JSON.stringify(meta.delimiter)] as [string, string]] : []),
                  [t("report.bounds"), meta.bounds ? meta.bounds.map((v) => formatNumber(v)).join(", ") : "—"],
                ]}
              />
              <UnitsEditor dataset={dataset} onSaved={(d) => void changed(d)} />

              <Heading>{t("report.coordinates")}</Heading>
              <KeyValues
                rows={[
                  [t("report.system"), t("report.cartesian")],
                  [t("report.lengthUnit"), meta.coordinates.length_unit ?? <span className="text-warn">{t("inspector.noUnit")}</span>],
                  [
                    t("report.coordinates"),
                    meta.coordinates.columns
                      ? `x=${meta.coordinates.columns.x ?? "—"}, y=${meta.coordinates.columns.y ?? "—"}, z=${meta.coordinates.columns.z ?? "—"} (${t(`report.coordSource.${meta.coordinates.source}` as MessageKey)})`
                      : t(`report.coordSource.${meta.coordinates.source}` as MessageKey),
                  ],
                ]}
              />
              {dataset.format === "csv" ? <MappingEditor dataset={dataset} onApplied={() => void changed()} /> : null}

              <Heading>{t("report.time")}</Heading>
              <p>
                {meta.time
                  ? t("report.timeInfo", { source: meta.time.source, distinct: meta.time.distinct, min: formatNumber(meta.time.min), max: formatNumber(meta.time.max) })
                  : t("report.noTime")}
              </p>
            </>
          ) : null}

          {display ? (
            <>
              <Heading>{t("report.display")}</Heading>
              <KeyValues
                rows={[
                  [t("report.display"), t(`report.displayKind.${display.kind}` as MessageKey)],
                  [t("report.points"), t("report.shown", { shown: formatCount(display.point_count), total: formatCount(display.points_total) })],
                  ...(display.kind === "mesh" || display.kind === "bbox" ? [[t("report.triangles", { count: formatCount(display.triangle_count) }), ""] as [string, string]] : []),
                  [t("report.method"), display.method ?? "—"],
                  [t("report.precision"), display.precision],
                  [t("report.origin"), display.origin.map((v) => formatNumber(v)).join(", ")],
                  [t("report.derivedAt"), formatDate(display.derived_at, locale)],
                ]}
              />
            </>
          ) : null}

          {preview ? (
            <>
              <Heading>{t("report.preview")}</Heading>
              <div className="overflow-x-auto rounded border border-line">
                <table className="num w-full text-left text-[11px]">
                  <thead className="bg-panel-2">
                    <tr>
                      {preview.columns.map((c, i) => (
                        <th key={i} className="px-2 py-1 font-medium whitespace-nowrap">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {preview.rows.map((row, r) => (
                      <tr key={r}>
                        {row.map((cell, c) => (
                          <td key={c} className="px-2 py-0.5 whitespace-nowrap">
                            {cell}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : null}

          <Heading>{t("report.history")}</Heading>
          <ol className="flex flex-col gap-1">
            {events.map((e) => (
              <li key={e.id} className="flex gap-3">
                <span className="num shrink-0 text-muted">{formatDate(e.created_at, locale)}</span>
                <span>{tCode("event", e.kind, e.kind === "validated" ? { ...(e.detail.issues as object) } : e.detail)}</span>
              </li>
            ))}
          </ol>
          <div className="mt-4 flex justify-end">
            <Button onClick={onClose}>{t("common.close")}</Button>
          </div>
        </div>
      ) : null}
    </Modal>
  );
}
