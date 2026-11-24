"use client";

import { useState } from "react";
import { ConfirmDialog } from "@/components/Dialog";
import { Badge, Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { series as seriesApi } from "@/lib/api/endpoints";
import type { Dataset, Series } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { seriesObject } from "../state/defaults";
import { addObject } from "../state/sceneOps";
import { useEditor } from "../state/store";

/** 시계열 목록: 장면에 넣기 · 지우기. */
export function SeriesPanel({ series, datasets, run }: { series: Series[]; datasets: Dataset[]; run: (action: () => Promise<unknown>) => Promise<void> }) {
  const { t } = useI18n();
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  const [deleting, setDeleting] = useState<Series | null>(null);
  if (!series.length) return null;

  const add = (item: Series) => {
    const first = datasets.find((d) => d.id === item.dataset_ids[0]);
    if (!first) return;
    const obj = seriesObject(item, first);
    edit((s) => addObject(s, obj));
    select(obj.id);
  };

  return (
    <div className="border-t border-line p-2">
      <h3 className="mb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{t("series.title")}</h3>
      <ul className="flex flex-col gap-1">
        {series.map((item) => {
          const known = item.times.filter((v): v is number => v !== null);
          return (
            <li key={item.id} className="flex flex-col gap-1 rounded border border-line p-2 text-[12px]">
              <div className="flex items-center gap-1">
                <span className="min-w-0 flex-1 truncate font-medium">{item.name}</span>
                <Badge>{t("series.steps", { count: item.dataset_ids.length })}</Badge>
              </div>
              <div className="num text-[11px] text-muted">
                {item.time_source === "field"
                  ? t("series.timeRange", { min: formatNumber(known[0]), max: formatNumber(known[known.length - 1]) })
                  : t("series.orderOnly")}
              </div>
              <div className="flex gap-1">
                <Button onClick={() => add(item)}>{t("data.addToScene")}</Button>
                <Button variant="danger" className="ml-auto" onClick={() => setDeleting(item)}>
                  {t("common.delete")}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      {deleting ? (
        <ConfirmDialog
          danger
          message={t("series.confirmDelete", { name: deleting.name })}
          confirmLabel={t("common.delete")}
          onClose={() => setDeleting(null)}
          onConfirm={() => {
            const target = deleting;
            setDeleting(null);
            void run(() => seriesApi.remove(target.id));
          }}
        />
      ) : null}
    </div>
  );
}
