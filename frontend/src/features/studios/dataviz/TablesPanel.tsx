"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Badge, Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { tables as api } from "@/lib/api/endpoints";
import { useEditor } from "@/features/editor/state/store";
import { newChart, type TableMeta } from "./chartTypes";
import { useChartSelection } from "./chartStore";
import { TextToChart } from "./TextToChart";

/** 표(CSV · 엑셀): 올리기 · 열 정보(단위 · 숫자 · 빈칸 · 이상치 수) · 앞부분 미리 보기 · 그래프 만들기. 원본은 바꾸지 않는다. */
export function TablesPanel({ projectId }: { projectId: number }) {
  const { t, tError } = useI18n();
  const edit = useEditor((s) => s.edit);
  const charts = useEditor((s) => s.scene.charts ?? []);
  const { tableId, setTable, setChart } = useChartSelection();
  const [list, setList] = useState<TableMeta[]>([]);
  const [open, setOpen] = useState<TableMeta | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const input = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => setList(await api.list(projectId)), [projectId]);
  useEffect(() => {
    refresh().catch(setError);
  }, [refresh]);
  useEffect(() => {
    if (!tableId) return setOpen(null);
    api.get(projectId, tableId).then(setOpen, setError);
  }, [projectId, tableId]);

  const upload = async (files: File[]) => {
    setBusy(true);
    setError(null);
    try {
      let last: TableMeta | null = null;
      for (const f of files) last = await api.upload(projectId, f);
      await refresh();
      if (last) setTable(last.id);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const makeChart = (table: TableMeta) => {
    const chart = newChart(table, charts.length);
    edit((s) => ({ ...s, charts: [...(s.charts ?? []), chart] }));
    setChart(chart.id);
  };

  return (
    <div className="flex h-full flex-col text-[12px]">
      <div className="flex flex-col gap-1 border-b border-line p-2">
        <Button variant="primary" disabled={busy} onClick={() => input.current?.click()}>{busy ? t("common.loading") : t("dv.upload")}</Button>
        <input ref={input} type="file" multiple accept=".csv,.xlsx" className="hidden" onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          e.target.value = "";
          void upload(files);
        }} />
        <p className="text-[11px] text-muted">{t("dv.uploadNote")}</p>
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        <details className="rounded border border-line p-1.5">
          <summary className="cursor-pointer text-[12px] font-medium">✦ {t("ft.title")}</summary>
          <div className="mt-1.5"><TextToChart projectId={projectId} onCreated={() => void refresh()} /></div>
        </details>
      </div>
      <ul className="divide-y divide-line">
        {list.length === 0 ? <li className="p-2 text-muted">{t("dv.noTables")}</li> : null}
        {list.map((tb) => (
          <li key={tb.id} className={`flex flex-col gap-1 p-2 ${tb.id === tableId ? "bg-panel-2" : ""}`}>
            <button type="button" className="text-left font-medium hover:text-accent" onClick={() => setTable(tb.id === tableId ? null : tb.id)}>{tb.file}</button>
            <span className="num text-[11px] text-muted">{t("dv.tableInfo", { rows: tb.rows, cols: tb.columns.length })}</span>
            <div className="flex gap-1">
              <Button onClick={() => makeChart(tb)}>{t("dv.makeChart")}</Button>
              <Button variant="ghost" onClick={() => void api.remove(projectId, tb.id).then(refresh, setError)}>{t("common.delete")}</Button>
            </div>
          </li>
        ))}
      </ul>
      {open ? (
        <div className="flex min-h-0 flex-col gap-1 overflow-auto border-t border-line p-2">
          <div className="font-semibold">{t("dv.columns")}</div>
          {open.columns.map((c) => (
            <div key={c.key} className="flex flex-wrap items-center gap-1 text-[11px]">
              <span className="font-medium">{c.name}</span>
              {c.unit ? <Badge tone="info">{c.unit}</Badge> : <Badge tone="warn">{t("dv.noUnit")}</Badge>}
              <span className="text-muted">{c.dtype === "number" ? t("dv.number") : t("dv.text")}</span>
              {c.missing ? <Badge tone="warn">{t("dv.missing", { count: c.missing })}</Badge> : null}
              {c.outliers ? <Badge tone="warn">{t("dv.outliers", { count: c.outliers })}</Badge> : null}
              {c.min !== undefined ? <span className="num text-muted">{c.min.toPrecision(4)} ~ {c.max!.toPrecision(4)}</span> : null}
            </div>
          ))}
          <p className="text-[11px] text-muted">{t("dv.originalNote", { sha: open.sha256.slice(0, 12) })}</p>
          <div className="overflow-auto">
            <table className="num text-[10px]">
              <thead>
                <tr>{open.columns.map((c) => <th key={c.key} className="px-1 text-left text-muted">{c.name}</th>)}</tr>
              </thead>
              <tbody>
                {(open.preview ?? []).slice(0, 20).map((row, i) => (
                  <tr key={i} className="border-t border-line">{row.map((v, k) => <td key={k} className="px-1">{v === null ? <span className="text-warn">—</span> : String(v)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </div>
  );
}
