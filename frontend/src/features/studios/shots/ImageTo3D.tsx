"use client";

import { useState } from "react";
import { Button, Notice, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { request } from "@/lib/api/client";

type Mode = "height" | "outline";

/**
 * 그림 → 3D 표면(무료, 이 컴퓨터). 높이 지도: 밝기 = 높이(AFM 은 색 막대 범위를 넣으면 측정값), 윤곽 세우기: 그림 모양을 두께로 세움.
 * 보이지 않는 면을 지어내지 않는다. 만든 표면은 데이터로 들어가 검증 · 표시 · 렌더된다.
 */
export function ImageTo3D({ projectId, onCreated }: { projectId: number; onCreated: (datasetId: number) => void }) {
  const { t, tError } = useI18n();
  const [file, setFile] = useState<File | null>(null);
  const [mode, setMode] = useState<Mode>("height");
  const [width, setWidth] = useState("1000");
  const [hMin, setHMin] = useState("0");
  const [hMax, setHMax] = useState("20");
  const [thickness, setThickness] = useState("50");
  const [threshold, setThreshold] = useState("0.5");
  const [smooth, setSmooth] = useState("0");
  const [invert, setInvert] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<string | null>(null);

  const make = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("mode", mode);
      form.append("width_nm", width);
      form.append("height_min_nm", hMin);
      form.append("height_max_nm", hMax);
      form.append("thickness_nm", thickness);
      form.append("threshold", threshold);
      form.append("smooth_px", smooth);
      form.append("invert", String(invert));
      const res = await request<{ dataset: { id: number; filename: string } }>(`/projects/${projectId}/image3d`, { method: "POST", body: form });
      onCreated(res.dataset.id);
      setDone(res.dataset.filename);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const num = (label: string, value: string, set: (v: string) => void, unit = "nm") => (
    <label className="flex items-center gap-1">
      <span className="w-24 shrink-0 text-muted">{label}</span>
      <TextInput className="num" type="number" value={value} onChange={(e) => set(e.target.value)} />
      <span className="w-6 text-[10px] text-muted">{unit}</span>
    </label>
  );

  return (
    <div className="flex flex-col gap-1 text-[11px]">
      <p className="text-muted">{t("img3d.about")}</p>
      <input type="file" accept="image/png,image/jpeg,image/tiff" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <Select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
        <option value="height">{t("img3d.mode.height")}</option>
        <option value="outline">{t("img3d.mode.outline")}</option>
      </Select>
      <p className="text-muted">{t(mode === "height" ? "img3d.heightNote" : "img3d.outlineNote")}</p>
      {num(t("img3d.width"), width, setWidth)}
      {mode === "height" ? (
        <>
          {num(t("img3d.hMin"), hMin, setHMin)}
          {num(t("img3d.hMax"), hMax, setHMax)}
        </>
      ) : (
        <>
          {num(t("img3d.thickness"), thickness, setThickness)}
          {num(t("img3d.threshold"), threshold, setThreshold, "0~1")}
        </>
      )}
      {num(t("img3d.smooth"), smooth, setSmooth, "px")}
      <Toggle label={t("img3d.invert")} checked={invert} onChange={setInvert} />
      <Button variant="primary" disabled={!file || busy} onClick={() => void make()}>{busy ? t("common.loading") : t("img3d.make")}</Button>
      {done ? <Notice tone="info">{t("img3d.done", { name: done })}</Notice> : null}
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </div>
  );
}
