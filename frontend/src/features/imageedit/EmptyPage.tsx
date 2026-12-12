"use client";

import { useEffect, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { PaperFigures } from "@/features/figure/PaperFigures";
import { useI18n } from "@/i18n/I18nProvider";
import { imageDocs, projects as projectApi } from "@/lib/api/endpoints";
import type { ProjectSummary } from "@/lib/api/types";
import type { Pixels } from "./pixels";
import type { ImageDoc, ImageEditSpec } from "./types";

/** 아직 아무것도 없는 흰 종이인가(사진이나 논문에서 가져온 그림이 아니라). */
export function isBlankPage(spec: ImageEditSpec, image: Pixels): boolean {
  if (spec.content !== "illustration" || spec.layers.length || spec.origin || spec.paper) return false;
  const step = Math.max(1, Math.floor(image.data.length / 4 / 4000)) * 4;
  for (let i = 0; i < image.data.length; i += step) if (image.data[i] < 255 || image.data[i + 1] < 255 || image.data[i + 2] < 255) return false;
  return true;
}

/** 흰 종이 위: 논문 그림을 찾아 온 사람이 막히지 않게, 읽은 논문의 그림을 바로 보여 준다. */
export function EmptyPage({ projectId, onDraw }: { projectId: number; onDraw: () => void }) {
  const { t, tError } = useI18n();
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [images, setImages] = useState<ImageDoc[]>([]);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    void projectApi.list().then(setProjects, setError);
    void imageDocs.all().then(setImages, setError);
  }, []);
  return (
    <div className="absolute inset-0 z-20 overflow-y-auto bg-bg/95 p-5">
      <div className="mx-auto flex max-w-3xl flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="min-w-0 flex-1 basis-80">
            <h2 className="text-[15px] font-semibold">{t("ep.title")}</h2>
            <p className="text-[12px] text-muted">{t("ep.help")}</p>
          </div>
          <Button onClick={onDraw}>{t("ep.draw")}</Button>
        </div>
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        <PaperFigures images={images} projects={projects} first={projectId} projectFor={async () => projectId} onError={setError} />
      </div>
    </div>
  );
}
