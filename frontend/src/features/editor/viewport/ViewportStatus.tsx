"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { Dataset, Scene } from "@/lib/api/types";
import { formatCount } from "@/lib/format";
import { inherited } from "../state/sceneOps";
import { useViewport } from "./viewportStore";

/** 뷰포트 왼쪽 아래 안내: 불러오는 중 · 실패 · 너무 큼 · 다시 만드는 중 · 기본 조명. */
export function ViewportStatus({ scene, datasets }: { scene: Scene; datasets: Dataset[] }) {
  const { t, tError } = useI18n();
  const loads = useViewport((s) => s.loads);
  const byId = new Map(datasets.map((d) => [d.id, d]));
  const lines: { tone: "muted" | "warn" | "err"; text: string }[] = [];

  for (const obj of scene.objects) {
    if (!obj.data || inherited(scene, obj.id, "hidden")) continue;
    const dataset = byId.get(obj.data.dataset_id);
    const load = loads[obj.id];
    if (dataset?.status === "processing") lines.push({ tone: "warn", text: t("viewport.updating", { name: obj.name }) });
    else if (dataset?.display?.kind === "bbox") {
      lines.push({ tone: "warn", text: t("viewport.tooLarge", { name: obj.name, count: formatCount(dataset.display.triangle_count) }) });
    } else if (load?.state === "loading") lines.push({ tone: "muted", text: t("viewport.loading") });
    else if (load?.state === "failed") lines.push({ tone: "err", text: t("viewport.failed", { name: obj.name, error: tError(load.error) }) });
  }
  if (!scene.objects.some((o) => o.type === "light" && !inherited(scene, o.id, "hidden"))) {
    lines.push({ tone: "muted", text: t("viewport.defaultLights") });
  }
  if (scene.section.enabled) lines.push({ tone: "muted", text: t("viewport.sectionNote") });

  return (
    <div className="pointer-events-none absolute bottom-2 left-2 flex max-w-[70%] flex-col gap-1">
      {lines.map((line, i) => (
        <span
          key={i}
          className={`w-fit rounded bg-panel/85 px-2 py-0.5 text-[11px] ${line.tone === "err" ? "text-err" : line.tone === "warn" ? "text-warn" : "text-muted"}`}
        >
          {line.text}
        </span>
      ))}
    </div>
  );
}
