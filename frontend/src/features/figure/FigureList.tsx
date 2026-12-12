"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { figures as figureApi, imageDocs, projects as projectApi, vectorSources, type VectorSource } from "@/lib/api/endpoints";
import type { ImageDoc } from "@/features/imageedit/types";
import type { FigureInfo, ProjectSummary } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { PaperFigures } from "./PaperFigures";
import { VectorImport } from "./VectorImport";

/** 논문 그림 목록 · 새 그림. */
export function FigureList() {
  const { t, tError, locale } = useI18n();
  const router = useRouter();
  const [list, setList] = useState<FigureInfo[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState<number | null>(null);
  const [name, setName] = useState("Figure 1");
  const [error, setError] = useState<unknown>(null);
  const [images, setImages] = useState<ImageDoc[]>([]);
  const [opening, setOpening] = useState(false);
  const [canvasSize, setCanvasSize] = useState("1600x1000");
  const fileInput = useRef<HTMLInputElement>(null);
  const [vector, setVector] = useState<{ project: number; source: VectorSource; name: string } | null>(null);
  const [over, setOver] = useState(false);

  useEffect(() => {
    void figureApi.all().then(setList, setError);
    void imageDocs.all().then(setImages, setError);
    void projectApi.list().then((ps) => {
      setProjects(ps);
      setProjectId((current) => current ?? ps[0]?.id ?? null);
    }, setError);
  }, []);

  /** 그림을 넣을 프로젝트. 하나도 없으면 "내 그림"을 만들어 쓴다(처음 온 사람이 막히지 않게). */
  const ensureProject = async (): Promise<number> => {
    if (projectId) return projectId;
    const existing = projects[0] ?? (await projectApi.list())[0];
    const id = existing?.id ?? (await projectApi.create(t("figure.myProject"))).id;
    setProjects(await projectApi.list());
    setProjectId(id);
    return id;
  };

  const create = async () => {
    try {
      const figure = await figureApi.create(await ensureProject(), name.trim() || "Figure");
      router.push(`/figure/${figure.id}`);
    } catch (e) {
      setError(e);
    }
  };
  const names = Object.fromEntries(projects.map((p) => [p.id, p.name]));
  /** 그림 파일 열기: 원본을 올리고(바뀌지 않음) 편집 문서를 만든 뒤 편집기로. */
  const openImage = async (file: File | undefined) => {
    if (!file) return;
    setOpening(true);
    setError(null);
    try {
      // PDF · SVG 는 그림 한 장이 아니라 선 · 도형 · 글자를 고칠 수 있는 모양으로 가져온다
      if (/\.(pdf|svg)$/i.test(file.name) || file.type === "application/pdf" || file.type === "image/svg+xml") return await openPaper(file);
      const project = await ensureProject();
      const asset = await figureApi.upload(project, file);
      const doc = await imageDocs.create(project, file.name.replace(/\.[^.]+$/, "") || "Image", asset.id);
      router.push(`/figure/image/${doc.id}`);
    } catch (e) {
      setError(e);
      setOpening(false);
    }
  };

  /** 논문 그림(PDF · SVG): 올리고 → PDF 는 쪽 · 영역 고르기 창, SVG 는 바로 모양으로. */
  const openPaper = async (file: File) => {
    try {
      const project = await ensureProject();
      const source = await vectorSources.upload(project, file);
      const docName = file.name.replace(/\.[^.]+$/, "") || "Figure";
      if (source.kind === "svg") {
        const out = await vectorSources.importShapes(project, source.sha256, docName, 0, null);
        return router.push(`/figure/image/${out.doc.id}`);
      }
      setVector({ project, source, name: docName });
      setOpening(false);
    } catch (e) {
      setError(e);
      setOpening(false);
    }
  };

  /** 빈 캔버스(모식도): 흰 PNG 를 원본으로 올리고 '설명 그림' 문서로 만든 뒤 '글 → 모식도' 탭으로. */
  const openBlank = async () => {
    setOpening(true);
    setError(null);
    try {
      const project = await ensureProject();
      const [w, h] = canvasSize.split("x").map(Number);
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, w, h);
      const blob = await new Promise<Blob>((ok, fail) => canvas.toBlob((b) => (b ? ok(b) : fail(new Error("canvas"))), "image/png"));
      const asset = await figureApi.upload(project, new File([blob], "schematic.png", { type: "image/png" }));
      const doc = await imageDocs.create(project, t("ie.blankName"), asset.id);
      await imageDocs.save(doc.id, doc.name, { ...doc.spec, content: "illustration" });
      router.push(`/figure/image/${doc.id}?schematic=1`);
    } catch (e) {
      setError(e);
      setOpening(false);
    }
  };

  const projectPicker = projects.length > 1 ? (
    <Field label={t("figure.saveTo")}>
      <Select value={projectId ?? ""} onChange={(e) => setProjectId(Number(e.target.value))}>
        {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </Select>
    </Field>
  ) : null;

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-3 p-4 text-[13px]">
      <h1 className="text-[16px] font-semibold">{t("nav.figure")}</h1>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      <PaperFigures images={images} projects={projects} projectFor={ensureProject} onError={setError} />
      <section className="flex flex-col gap-3 rounded border border-line bg-panel p-3">
        <div>
          <h2 className="text-[14px] font-semibold">{t("ie.listTitle")}</h2>
          <p className="text-[12px] text-muted">{t("ie.listIntro")}</p>
        </div>
        <div className={`flex flex-col items-center gap-2 rounded border-2 border-dashed px-4 py-7 text-center ${over ? "border-accent bg-accent/10" : "border-line"}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); if (!opening) void openImage(e.dataTransfer.files[0]); }}>
          <Button variant="primary" disabled={opening} onClick={() => fileInput.current?.click()}>{opening ? t("vi.uploading") : t("ie.open")}</Button>
          <p className="text-[12px] text-muted">{t("ie.dropHelp")}</p>
          <ul className="text-left text-[12px] text-muted">
            <li>{t("ie.openPdf")}</li>
            <li>{t("ie.openPhoto")}</li>
          </ul>
          <input ref={fileInput} type="file" accept=".png,.jpg,.jpeg,.tif,.tiff,.svg,.pdf" className="hidden" onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            void openImage(file);
          }} />
        </div>
        <div className="flex flex-wrap items-end gap-2">
          {projectPicker}
          <span className="ml-auto" />
          <Field label={t("ie.blankSize")}>
            <Select value={canvasSize} onChange={(e) => setCanvasSize(e.target.value)}>
              {["1600x1000", "1200x1200", "1000x1600", "2400x1000"].map((v) => <option key={v} value={v}>{v.replace("x", " × ")}</option>)}
            </Select>
          </Field>
          <Button disabled={opening} onClick={() => void openBlank()}>{t("ie.blank")}</Button>
        </div>
        {vector ? (
          <VectorImport projectId={vector.project} source={vector.source} name={vector.name} onCancel={() => setVector(null)}
            onDone={(id) => router.push(`/figure/image/${id}`)} />
        ) : null}
        {images.length === 0 ? <p className="text-[12px] text-muted">{t("ie.empty")}</p> : (
          <ul className="divide-y divide-line rounded border border-line">
            {images.map((d) => (
              <li key={d.id} className="flex items-center gap-2 px-3 py-2">
                <Link className="font-medium text-accent hover:underline" href={`/figure/image/${d.id}`}>{d.name}</Link>
                <span className="text-[11px] text-muted">{names[d.project_id] ?? `#${d.project_id}`}</span>
                <span className="num ml-auto text-[11px] text-muted">{formatDate(d.updated_at, locale)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <h2 className="mt-2 text-[14px] font-semibold">{t("figure.composeTitle")}</h2>
      <p className="text-[12px] text-muted">{t("figure.intro")}</p>
      <div className="flex flex-wrap items-end gap-2 rounded border border-line bg-panel p-3">
        {projectPicker}
        <Field label={t("common.name")}>
          <TextInput value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Button onClick={() => void create()}>
          {t("figure.create")}
        </Button>
      </div>
      {list.length === 0 ? <p className="text-muted">{t("figure.empty")}</p> : <ul className="divide-y divide-line rounded border border-line bg-panel">
        {list.map((f) => (
          <li key={f.id} className="flex items-center gap-2 px-3 py-2">
            <Link className="font-medium text-accent hover:underline" href={`/figure/${f.id}`}>
              {f.name}
            </Link>
            <span className="text-[11px] text-muted">{names[f.project_id] ?? `#${f.project_id}`}</span>
            <span className="num text-[11px] text-muted">
              {f.spec.width_mm} × {f.spec.height_mm} mm · {f.spec.rows} × {f.spec.cols}
            </span>
            <span className="num ml-auto text-[11px] text-muted">{formatDate(f.updated_at, locale)}</span>
          </li>
        ))}
      </ul>}
    </div>
  );
}
