"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ConfirmDialog, PromptDialog } from "@/components/Dialog";
import { Badge, Button, Notice, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { datasets as datasetApi, series as seriesApi } from "@/lib/api/endpoints";
import type { AnalysisKind, Capabilities, Dataset, Series, StudioMode } from "@/lib/api/types";
import { formatBytes } from "@/lib/format";
import { availableKinds, defaultParams } from "../analysis/analysisDefaults";
import { analysisObject, datasetObject } from "../state/defaults";
import { addObject, usesDataset } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { DatasetDetails } from "./DatasetDetails";
import { SeriesPanel } from "./SeriesPanel";
import { isPdf, setPendingPdf } from "../../storyboard/pendingPdf";
import { UPLOAD_CATEGORIES } from "../../studios/modes";

const VTK = ["vtk", "vtu", "vtp", "vti"];

const STATUS_TONE = { processing: "info", ready: "ok", failed: "err", cancelled: "muted" } as const;

interface Props {
  projectId: number;
  /** 모드마다 올릴 수 있는 파일이 다르다(3D 애니메이션: 분자 파일, 데이터 시각화: CSV · 격자, 시뮬레이션: 계산 결과). */
  mode?: StudioMode | null;
  datasets: Dataset[];
  series: Series[];
  capabilities: Capabilities | null;
  refresh: () => Promise<void>;
  addWhenReady: (id: number) => void;
}

/** 데이터 패널: 올리기 · 견본 · 목록 · 장면에 넣기 · 계산 · 시계열 · 자세히 · 삭제. */
export function DataPanel({ projectId, mode, datasets, series, capabilities, refresh, addWhenReady }: Props) {
  const { t, tError } = useI18n();
  const router = useRouter();
  const scene = useEditor((s) => s.scene);
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<unknown>(null);
  const [details, setDetails] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<Dataset | null>(null);
  const [picked, setPicked] = useState<number[]>([]);
  const [naming, setNaming] = useState(false);
  const formats = capabilities?.formats ?? [];
  const inMode = (f: { category: string }) => !mode || UPLOAD_CATEGORIES[mode].includes(f.category);
  const supported = formats.filter((f) => f.implemented && inMode(f));
  const notYet = formats.filter((f) => !f.implemented && inMode(f));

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

  const analyze = (dataset: Dataset, kind: AnalysisKind) => {
    const obj = analysisObject(dataset, defaultParams(kind, dataset), `${t(`analysis.${kind}` as MessageKey)} · ${dataset.filename}`);
    edit((s) => addObject(s, obj));
    select(obj.id);
  };

  const togglePick = (id: number) => setPicked((list) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]));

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
          accept={[...supported.map((f) => `.${f.ext}`), ".pdf"].join(",")}
          onChange={(e) => {
            const all = [...(e.target.files ?? [])];
            e.target.value = "";
            const paper = all.find(isPdf);
            if (paper) {
              setPendingPdf(paper); // 논문 PDF 는 이 프로젝트 그대로 논문 → 영상 화면으로
              router.push(`/paper?project=${projectId}`);
              return;
            }
            void run(async () => {
              for (const file of all) addWhenReady((await datasetApi.upload(projectId, file)).dataset.id);
            });
          }}
        />
        <p className="text-[11px] text-muted">{t("data.formats", { formats: supported.map((f) => f.label) })}</p>
        <p className="text-[11px] text-muted">{t("data.pdfHint")}</p>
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
                {VTK.includes(d.format) && d.status === "ready" ? (
                  <input type="checkbox" aria-label={t("series.pick", { name: d.filename })} checked={picked.includes(d.id)} onChange={() => togglePick(d.id)} />
                ) : null}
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
                {availableKinds(d).length ? (
                  <Select
                    aria-label={t("analysis.add")}
                    className="w-auto"
                    value=""
                    onChange={(e) => {
                      if (e.target.value) analyze(d, e.target.value as AnalysisKind);
                    }}
                  >
                    <option value="">{t("analysis.add")}</option>
                    {availableKinds(d).map((kind) => (
                      <option key={kind} value={kind}>
                        {t(`analysis.${kind}` as MessageKey)}
                      </option>
                    ))}
                  </Select>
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
      <div className="flex flex-col gap-1 border-t border-line p-2">
        <Button disabled={picked.length < 2} onClick={() => setNaming(true)}>
          {t("series.make", { count: picked.length })}
        </Button>
        <p className="text-[11px] text-muted">{t("series.help")}</p>
      </div>
      <SeriesPanel series={series} datasets={datasets} run={run} />
      {naming ? (
        <PromptDialog
          title={t("series.name")}
          initial={t("series.defaultName")}
          confirmLabel={t("common.create")}
          onClose={() => setNaming(false)}
          onConfirm={(name) => {
            setNaming(false);
            const ids = picked;
            setPicked([]);
            void run(() => seriesApi.create(projectId, name, ids));
          }}
        />
      ) : null}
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
