"use client";

import { useEffect, useState } from "react";
import { editorGate } from "@/features/costs/policyGate";
import { EditByWords } from "@/features/costs/EditByWords";
import { useEditor } from "@/features/editor/state/store";
import { useI18n } from "@/i18n/I18nProvider";
import { tables } from "@/lib/api/endpoints";
import type { ChartSpec, TableColumn } from "./chartTypes";
import { useChartSelection } from "./chartStore";

/**
 * 그래프 말로 고치기(AI): 그래프 아래 막대. 지금 고른 그래프 하나만 보내고, 표 · 거르기는 서버가 막는다.
 * 미리 보기는 편집기의 preview 장면(그래프만 바뀐 것)으로, [적용]하면 실행 취소 한 번짜리 편집. 제출처가 있으면 잠금.
 */
export function ChartWords({ projectId }: { projectId: number }) {
  const { t } = useI18n();
  const charts = useEditor((s) => s.scene.charts) ?? [];
  const venue = useEditor((s) => s.scene.publication?.venue ?? null);
  const setPreview = useEditor((s) => s.setPreview);
  const edit = useEditor((s) => s.edit);
  const chartId = useChartSelection((s) => s.chartId);
  const spec = charts.find((c) => c.id === chartId) ?? charts[0] ?? null;
  const [columns, setColumns] = useState<TableColumn[]>([]);
  const tableId = spec?.table_id ?? null;

  useEffect(() => {
    if (!tableId) return;
    let alive = true;
    tables.get(projectId, tableId).then((m) => alive && setColumns(m.columns), () => alive && setColumns([]));
    return () => { alive = false; };
  }, [projectId, tableId]);

  if (!spec) return null;
  const swap = (s: { charts?: ChartSpec[] }, next: ChartSpec) => (s.charts ?? []).map((c) => (c.id === spec.id ? next : c));
  return (
    <EditByWords<ChartSpec> projectId={async () => projectId} target="chart" doc={spec} gateFor={() => editorGate("ai_text_assist")}
      context={{ columns: columns.map((c) => c.key), column_details: columns.map(({ key, name, unit, dtype }) => ({ key, name, unit, dtype })) }}
      locked={Boolean(venue)} lockedReason={t("ai.edit.lockedScene", { venue: venue ?? "" })} placeholder={t("ai.edit.chartPlaceholder")}
      onPreview={(p) => {
        const scene = useEditor.getState().scene;
        setPreview(p ? { scene: { ...scene, charts: swap(scene, p) }, label: t("ai.edit.previewLabel") } : null);
      }}
      onApply={(p) => {
        setPreview(null);
        edit((s) => ({ ...s, charts: swap(s, p) }));
      }} />
  );
}
