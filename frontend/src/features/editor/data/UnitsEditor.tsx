"use client";

import { useState } from "react";
import { Badge, Button, Notice, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { datasets as datasetApi } from "@/lib/api/endpoints";
import type { Dataset } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";

/** 변수 표와 단위 입력. 단위는 기록만 하고 값은 바꾸지 않는다. */
export function UnitsEditor({ dataset, onSaved }: { dataset: Dataset; onSaved: (d: Dataset) => void }) {
  const { t, tError } = useI18n();
  const meta = dataset.meta!;
  const [units, setUnits] = useState<Record<string, string>>(() => Object.fromEntries(meta.variables.map((v) => [v.key, v.unit ?? ""])));
  const [lengthUnit, setLengthUnit] = useState(meta.coordinates.length_unit ?? "");
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const busy = dataset.status === "processing";

  const save = async () => {
    setError(null);
    setSaved(false);
    const variables: Record<string, string | null> = {};
    for (const v of meta.variables) {
      const next = units[v.key]?.trim() || null;
      if (next !== (v.unit ?? null)) variables[v.key] = next;
    }
    const body: { variables: Record<string, string | null>; length_unit?: string | null } = { variables };
    const nextLength = lengthUnit.trim() || null;
    if (nextLength !== (meta.coordinates.length_unit ?? null)) body.length_unit = nextLength;
    try {
      onSaved(await datasetApi.setUnits(dataset.id, body));
      setSaved(true);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="mt-2 flex flex-col gap-2">
      <div className="overflow-x-auto rounded border border-line">
        <table className="num w-full min-w-[560px] text-left text-[11px]">
          <thead className="bg-panel-2 text-muted">
            <tr>
              <th className="px-2 py-1 font-medium">{t("report.variable")}</th>
              <th className="px-2 py-1 font-medium">{t("report.association")}</th>
              <th className="px-2 py-1 font-medium">{t("report.components")}</th>
              <th className="px-2 py-1 font-medium">{t("report.min")}</th>
              <th className="px-2 py-1 font-medium">{t("report.max")}</th>
              <th className="px-2 py-1 font-medium">{t("report.nan")}</th>
              <th className="px-2 py-1 font-medium">{t("inspector.unit")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {meta.variables.map((v) => (
              <tr key={v.key}>
                <td className="px-2 py-1 font-medium">{v.name}</td>
                <td className="px-2 py-1">{t(v.association === "point" ? "inspector.point" : "inspector.cell")}</td>
                <td className="px-2 py-1">{v.components}</td>
                <td className="px-2 py-1">{v.min.map((x) => formatNumber(x)).join(", ")}</td>
                <td className="px-2 py-1">{v.max.map((x) => formatNumber(x)).join(", ")}</td>
                <td className={`px-2 py-1 ${v.nan_count ? "text-warn" : ""}`}>{v.nan_count}</td>
                <td className="px-2 py-1">
                  <div className="flex items-center gap-1">
                    <TextInput
                      aria-label={`${v.name} ${t("inspector.unit")}`}
                      className="w-24"
                      maxLength={32}
                      value={units[v.key] ?? ""}
                      placeholder={t("inspector.noUnit")}
                      disabled={busy}
                      onChange={(e) => setUnits((u) => ({ ...u, [v.key]: e.target.value }))}
                    />
                    {v.unit_source ? <Badge>{t(`report.unitSource.${v.unit_source}`)}</Badge> : null}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1">
          <span className="text-[11px] text-muted">{t("report.lengthUnit")}</span>
          <TextInput className="w-28" maxLength={32} value={lengthUnit} placeholder={t("inspector.noUnit")} disabled={busy} onChange={(e) => setLengthUnit(e.target.value)} />
        </label>
        <Button variant="primary" onClick={() => void save()} disabled={busy}>
          {t("report.saveUnits")}
        </Button>
      </div>
      {saved ? <Notice tone="ok">{t("report.unitsSaved")}</Notice> : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </div>
  );
}
