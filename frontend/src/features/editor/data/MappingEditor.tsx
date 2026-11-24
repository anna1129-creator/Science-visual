"use client";

import { useState } from "react";
import { Button, Field, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { datasets as datasetApi } from "@/lib/api/endpoints";
import type { Dataset } from "@/lib/api/types";

/** CSV 좌표 · 시간 열 고르기. 원본은 그대로 두고 다시 검증한다. */
export function MappingEditor({ dataset, onApplied }: { dataset: Dataset; onApplied: () => void }) {
  const { t, tError } = useI18n();
  const meta = dataset.meta!;
  const numeric = (meta.columns ?? []).filter((c) => c.numeric).map((c) => c.name);
  const coords = meta.coordinates.columns ?? { x: null, y: null, z: null };
  const [x, setX] = useState(coords.x ?? numeric[0] ?? "");
  const [y, setY] = useState(coords.y ?? numeric[1] ?? "");
  const [z, setZ] = useState(coords.z ?? "");
  const [time, setTime] = useState(meta.time?.column ?? "");
  const [error, setError] = useState<unknown>(null);
  const busy = dataset.status === "processing";

  const apply = async () => {
    setError(null);
    try {
      await datasetApi.setMapping(dataset.id, { x, y, z: z || null, time: time || null });
      onApplied();
    } catch (e) {
      setError(e);
    }
  };

  const options = numeric.map((n) => (
    <option key={n} value={n}>
      {n}
    </option>
  ));

  return (
    <div className="mt-2 flex flex-col gap-2 rounded border border-line p-2">
      <span className="text-[11px] font-semibold text-muted">{t("report.mapping")}</span>
      <p className="text-[11px] text-muted">{t("report.mappingHelp")}</p>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Field label="x">
          <Select value={x} onChange={(e) => setX(e.target.value)}>
            {options}
          </Select>
        </Field>
        <Field label="y">
          <Select value={y} onChange={(e) => setY(e.target.value)}>
            {options}
          </Select>
        </Field>
        <Field label="z">
          <Select value={z} onChange={(e) => setZ(e.target.value)}>
            <option value="">{t("report.noZ")}</option>
            {options}
          </Select>
        </Field>
        <Field label={t("report.time")}>
          <Select value={time} onChange={(e) => setTime(e.target.value)}>
            <option value="">{t("report.noTimeColumn")}</option>
            {options}
          </Select>
        </Field>
      </div>
      <Button className="self-start" variant="primary" disabled={busy || !x || !y} onClick={() => void apply()}>
        {t("report.mappingSave")}
      </Button>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </div>
  );
}
