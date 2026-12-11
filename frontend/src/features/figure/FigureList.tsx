"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { figures as figureApi, imageDocs, projects as projectApi } from "@/lib/api/endpoints";
import type { ImageDoc } from "@/features/imageedit/types";
import type { FigureInfo, ProjectSummary } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { rasterizeSvg } from "./rasterizeSvg";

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

  useEffect(() => {
    void figureApi.all().then(setList, setError);
    void imageDocs.all().then(setImages, setError);
    void projectApi.list().then((ps) => {
      setProjects(ps);
      setProjectId((current) => current ?? ps[0]?.id ?? null);
    }, setError);
  }, []);

  const create = async () => {
    if (!projectId) return;
    try {
      const figure = await figureApi.create(projectId, name.trim() || "Figure");
      router.push(`/figure/${figure.id}`);
    } catch (e) {
      setError(e);
    }
  };
  const names = Object.fromEntries(projects.map((p) => [p.id, p.name]));
  /** 그림 파일 열기: 원본을 올리고(바뀌지 않음) 편집 문서를 만든 뒤 편집기로. */
  const openImage = async (file: File | undefined) => {
    if (!file || !projectId) return;
    setOpening(true);
    try {
      // SVG 는 브라우저가 고해상도 PNG 로 그려서 올린다(레이어는 내보낼 때 다시 벡터)
      const image = /\.svg$/i.test(file.name) || file.type === "image/svg+xml" ? await rasterizeSvg(file) : file;
      const asset = await figureApi.upload(projectId, image);
      const doc = await imageDocs.create(projectId, file.name.replace(/\.[^.]+$/, "") || "Image", asset.id);
      router.push(`/figure/image/${doc.id}`);
    } catch (e) {
      setError(e);
      setOpening(false);
    }
  };

  /** 빈 캔버스(모식도): 흰 PNG 를 원본으로 올리고 '설명 그림' 문서로 만든 뒤 '글 → 모식도' 탭으로. */
  const openBlank = async () => {
    if (!projectId) return;
    setOpening(true);
    try {
      const [w, h] = canvasSize.split("x").map(Number);
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, w, h);
      const blob = await new Promise<Blob>((ok, fail) => canvas.toBlob((b) => (b ? ok(b) : fail(new Error("canvas"))), "image/png"));
      const asset = await figureApi.upload(projectId, new File([blob], "schematic.png", { type: "image/png" }));
      const doc = await imageDocs.create(projectId, t("ie.blankName"), asset.id);
      await imageDocs.save(doc.id, doc.name, { ...doc.spec, content: "illustration" });
      router.push(`/figure/image/${doc.id}?schematic=1`);
    } catch (e) {
      setError(e);
      setOpening(false);
    }
  };

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-3 p-4 text-[13px]">
      <h1 className="text-[16px] font-semibold">{t("nav.figure")}</h1>
      <section className="flex flex-col gap-2 rounded border border-accent/50 bg-panel p-3">
        <h2 className="text-[14px] font-semibold">{t("ie.listTitle")}</h2>
        <p className="text-[12px] text-muted">{t("ie.listIntro")}</p>
        <div className="flex flex-wrap items-end gap-2">
          <Field label={t("figure.project")}>
            <Select value={projectId ?? ""} onChange={(e) => setProjectId(Number(e.target.value))}>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </Field>
          <Button variant="primary" disabled={!projectId || opening} onClick={() => fileInput.current?.click()}>
            {opening ? t("common.loading") : t("ie.open")}
          </Button>
          <input ref={fileInput} type="file" accept=".png,.jpg,.jpeg,.tif,.tiff,.svg,.pdf" className="hidden" onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            void openImage(file);
          }} />
          <Field label={t("ie.blankSize")}>
            <Select value={canvasSize} onChange={(e) => setCanvasSize(e.target.value)}>
              {["1600x1000", "1200x1200", "1000x1600", "2400x1000"].map((v) => <option key={v} value={v}>{v.replace("x", " × ")}</option>)}
            </Select>
          </Field>
          <Button disabled={!projectId || opening} onClick={() => void openBlank()}>{t("ie.blank")}</Button>
        </div>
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
      <p className="text-[12px] text-muted">{t("figure.intro")}</p>
      <div className="flex flex-wrap items-end gap-2 rounded border border-line bg-panel p-3">
        <Field label={t("figure.project")}>
          <Select value={projectId ?? ""} onChange={(e) => setProjectId(Number(e.target.value))}>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("common.name")}>
          <TextInput value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Button variant="primary" disabled={!projectId} onClick={() => void create()}>
          {t("figure.create")}
        </Button>
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
      {list.length === 0 ? <p className="text-muted">{t("figure.empty")}</p> : null}
      <ul className="divide-y divide-line rounded border border-line bg-panel">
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
      </ul>
    </div>
  );
}
