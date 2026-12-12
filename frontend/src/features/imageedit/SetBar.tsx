"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { binary } from "@/lib/api/client";
import { imageDocs } from "@/lib/api/endpoints";
import { pagesOf } from "./pages";
import type { ImageDoc } from "./types";

/** 장면마다 따로 만든 그림들 사이를 오가는 줄: 전체 그림 · 1 · 2 · 3 … 그리고 모두 저장. */
export function SetBar({ docId, of, onLeave, onShow, onError }: {
  docId: number;
  /** 원래(전체) 그림의 번호. */
  of: number;
  /** 다른 그림으로 가거나 모두 저장하기 전에 지금 그림을 저장한다. */
  onLeave: () => Promise<void>;
  /** 이 줄이 생겨 그림 자리가 좁아졌을 때. */
  onShow: () => void;
  onError: (e: unknown) => void;
}) {
  const { t } = useI18n();
  const [all, setAll] = useState<ImageDoc[]>([]);
  const [busy, setBusy] = useState(0);
  useEffect(() => { void imageDocs.all().then(setAll, onError); }, [docId]); // eslint-disable-line react-hooks/exhaustive-deps
  const { whole, pages } = pagesOf(all, of);
  const shown = pages.length > 0;
  useEffect(() => { if (shown) onShow(); }, [shown]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!shown) return null;
  const save = async () => {
    try {
      await onLeave();
      for (const [i, d] of pages.entries()) {
        setBusy(i + 1);
        const { buffer } = await binary(`/image-docs/${d.id}/export?format=png`);
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([buffer]));
        a.download = `${d.spec.set!.index}_${d.spec.set!.name || "scene"}.png`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      }
    } catch (e) {
      onError(e);
    } finally {
      setBusy(0);
    }
  };
  const tab = (active: boolean) => `shrink-0 max-w-44 truncate rounded border px-2 py-0.5 ${active ? "border-accent bg-accent/15 font-medium text-ink" : "border-line text-muted hover:text-ink"}`;
  return (
    <nav aria-label={t("set.title")} className="flex shrink-0 items-center gap-1.5 border-b border-line bg-panel px-3 py-1 text-[12px]">
      <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto">
        {whole ? <Link href={`/figure/image/${whole.id}`} onClick={() => void onLeave()} className={tab(whole.id === docId)}>{t("set.whole")}</Link> : null}
        {pages.map((d) => (
          <Link key={d.id} href={`/figure/image/${d.id}`} onClick={() => void onLeave()} aria-current={d.id === docId ? "page" : undefined} title={d.spec.set!.name} className={tab(d.id === docId)}>
            <b className="num mr-1">{d.spec.set!.index}</b>{d.spec.set!.name}
          </Link>
        ))}
      </div>
      <Button disabled={busy > 0} onClick={() => void save()}>{busy ? t("set.savingAll", { n: busy, all: pages.length }) : t("set.saveAll", { count: pages.length })}</Button>
    </nav>
  );
}
