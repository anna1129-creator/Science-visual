"use client";

import { useState } from "react";
import { Button, Notice, TextInput } from "@/components/ui";
import { AiTaskButton } from "@/features/costs/AiTaskButton";
import { editorGate } from "@/features/costs/policyGate";
import { useEditor } from "@/features/editor/state/store";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { tables } from "@/lib/api/endpoints";
import type { TableMeta } from "./chartTypes";
import { chartFromSuggestion, verifiedCsv, type TextChartResult } from "./textChart";
import { useChartSelection } from "./chartStore";

/**
 * 글 → 표 · 그래프(AI, 유료 · 보낼 때마다 요금 확인): 글이나 PDF 속 숫자를 칸마다 원문 인용과 함께 뽑고,
 * 서버가 인용이 원문에 있는지 · 그 안에 값이 쓰여 있는지 대조한다. 표에는 확인된 값만 넣고, 그래프는 그 표로 그린다.
 */
export function TextToChart({ projectId, onCreated }: { projectId: number; onCreated: (table: TableMeta) => void }) {
  const { t, tError } = useI18n();
  const venue = useEditor((s) => s.scene.publication?.venue ?? null);
  const edit = useEditor((s) => s.edit);
  const setChart = useChartSelection((s) => s.setChart);
  const setTable = useChartSelection((s) => s.setTable);
  const [text, setText] = useState("");
  const [instruction, setInstruction] = useState("");
  const [pdf, setPdf] = useState<File | null>(null);
  const [result, setResult] = useState<TextChartResult | null>(null);
  const [name, setName] = useState("from_text");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const create = async () => {
    if (!result) return;
    setBusy(true);
    setError(null);
    try {
      const { csv } = verifiedCsv(result);
      const table = await tables.upload(projectId, new File([csv], `${name.trim() || "from_text"}.csv`, { type: "text/csv" }));
      const chart = chartFromSuggestion(table, result, (useEditor.getState().scene.charts ?? []).length);
      edit((s) => ({ ...s, charts: [...(s.charts ?? []), chart] }));
      setTable(table.id);
      setChart(chart.id);
      onCreated(table);
      setResult(null);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  if (venue) return <p className="text-[11px] text-muted">{t("error.ai_locked_by_venue")}</p>;
  const usable = result ? verifiedCsv(result).rows : 0;
  return (
    <div className="flex flex-col gap-1.5 text-[12px]">
      <p className="text-[11px] text-muted">{t("ft.chartAbout")}</p>
      <textarea className="min-h-24 rounded border border-line bg-bg p-1.5 text-[12px]" value={text} maxLength={30000}
        placeholder={t("ft.textPlaceholder")} onChange={(e) => setText(e.target.value)} />
      <label className="flex items-center gap-1 text-[11px] text-muted">
        {t("ft.orPdf")}
        <input type="file" accept="application/pdf" className="min-w-0 text-[11px]" onChange={(e) => setPdf(e.target.files?.[0] ?? null)} />
      </label>
      <TextInput value={instruction} maxLength={1000} placeholder={t("ft.chartInstruction")} onChange={(e) => setInstruction(e.target.value)} />
      <AiTaskButton projectId={async () => projectId} task="text_to_chart" label={t("ft.extract")} payload={{ text, instruction }} file={pdf}
        disabled={!text.trim() && !pdf} gateFor={() => editorGate("ai_text_assist")}
        onResult={(r) => { setResult(r as unknown as TextChartResult); setName(pdf?.name.replace(/\.pdf$/i, "") || "from_text"); }} />
      {result ? (
        <div className="flex flex-col gap-1 rounded border border-line p-1.5">
          <div className="text-[11px]">{t("ft.counts", { verified: result.counts.verified, cells: result.counts.cells })}</div>
          {result.notes ? <p className="text-[11px] text-muted">{result.notes}</p> : null}
          <div className="max-h-64 overflow-auto">
            <table className="num text-[11px]">
              <thead>
                <tr>{result.columns.map((c) => <th key={c.key} className="px-1 text-left text-muted">{c.name}{c.unit ? ` [${c.unit}]` : ""}</th>)}</tr>
              </thead>
              <tbody>
                {result.rows.map((r, i) => (
                  <tr key={i} className="border-t border-line">
                    {result.columns.map((c) => {
                      const cell = r.cells[c.key];
                      if (!cell) return <td key={c.key} className="px-1 text-muted">—</td>;
                      const why = cell.verified ? `p.${cell.verified_page ?? "-"} · ${cell.quote}` : `${t(`ft.reason.${cell.reason}` as MessageKey)}\n${cell.quote}`;
                      return (
                        <td key={c.key} title={why} className={`px-1 ${cell.verified ? "" : "text-warn line-through"}`}>
                          {String(cell.value)} {cell.verified ? <span className="text-ok">✓</span> : "⚠"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-[11px] text-muted">{t("ft.onlyVerified")}</p>
          <div className="flex items-center gap-1">
            <TextInput value={name} maxLength={80} aria-label={t("ft.tableName")} onChange={(e) => setName(e.target.value)} />
            <Button variant="primary" disabled={busy || usable === 0} onClick={() => void create()}>{t("ft.makeTable")}</Button>
            <Button variant="ghost" onClick={() => setResult(null)}>{t("common.cancel")}</Button>
          </div>
        </div>
      ) : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </div>
  );
}
