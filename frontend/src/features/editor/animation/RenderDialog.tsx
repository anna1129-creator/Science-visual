"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, Field, Notice, Select, TextInput, Toggle } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { renders } from "@/lib/api/endpoints";
import type { GpuReport, RenderSettings } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { ApprovalDialog } from "../publication/ApprovalDialog";
import { usePublicationCheck, withApproval } from "../publication/publication";
import { useEditor } from "../state/store";
import { frameCount } from "./evaluate";

const SIZES: Record<Exclude<RenderSettings["resolution"], "custom">, [number, number]> = { "1080p": [1920, 1080], "2k": [2560, 1440], "4k": [3840, 2160] };

/** 렌더 설정 → 서버 렌더(Blender). 저장된 장면을 쓰므로 먼저 저장한다. */
export function RenderDialog({ projectId, time, flush, onClose }: { projectId: number; time: number; flush: () => Promise<boolean>; onClose: () => void }) {
  const { t, tCode, tError } = useI18n();
  const anim = useEditor((s) => s.scene.animation);
  const publication = useEditor((s) => s.scene.publication);
  const edit = useEditor((s) => s.edit);
  const { check: policy } = usePublicationCheck(publication);
  const processing = policy?.features.find((f) => f.feature === "ai_processing") ?? null;
  const [asking, setAsking] = useState(false);
  const [settings, setSettings] = useState<RenderSettings>({
    resolution: "1080p",
    width: 1920,
    height: 1080,
    output: "mp4",
    still: false,
    time,
    fps: null,
    duration: null,
    samples: 64,
    shading: "lit",
    shadows: "soft",
    anti_aliasing: "standard",
    denoise: false,
    transparent: false,
    projection: "perspective",
    engine: "cycles",
    device: "auto",
    target: "local",
    look: "scientific",
    captions: true,
    profile: "custom",
    start: 0,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [started, setStarted] = useState<number | null>(null);
  const [gpu, setGpu] = useState<GpuReport | "checking" | null>(null);
  const checkGpu = async () => {
    setGpu("checking");
    try {
      setGpu(await renders.gpus());
    } catch {
      setGpu({ blender: false, available: {}, auto: null, names: [], error: "probe_failed" });
    }
  };
  const gpuText =
    gpu === null
      ? null
      : gpu === "checking"
        ? t("render.gpuChecking")
        : gpu.error || !gpu.blender
          ? t("render.gpuFailed")
          : gpu.auto && gpu.auto !== "CPU"
            ? t("render.gpuFound", { kind: gpu.auto, names: gpu.names.join(", ") })
            : t("render.gpuNone");
  const set = (patch: Partial<RenderSettings>) => setSettings((s) => ({ ...s, ...patch }));
  const [w, h] = settings.resolution === "custom" ? [settings.width, settings.height] : SIZES[settings.resolution];
  const frames = settings.still ? 1 : frameCount(anim);
  const oddForMp4 = settings.output === "mp4" && (w % 2 !== 0 || h % 2 !== 0);

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      if (!(await flush())) {
        setError(useEditor.getState().saveError);
        return;
      }
      const job = await renders.start(projectId, settings);
      setStarted(job.render.id);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div className="flex max-h-full w-full max-w-lg flex-col gap-2 overflow-auto rounded border border-line bg-panel p-4 text-[12px]" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-[14px] font-semibold">{t("render.title")}</h2>
        <p className="text-[11px] text-muted">{t("render.serverNote")}</p>
        <div className="flex flex-wrap items-center gap-2">
          <Button disabled={gpu === "checking"} onClick={() => void checkGpu()}>
            {t("render.gpuCheck")}
          </Button>
          <Select
            value={settings.profile}
            aria-label={t("render.profile")}
            onChange={(e) => {
              const profile = e.target.value as RenderSettings["profile"];
              if (profile === "preview")
                set({ profile, engine: "cycles", device: "auto", look: "cinematic", target: "local", resolution: "custom", width: 640, height: 360, samples: 24, denoise: true, fps: 12 });
              else if (profile === "final")
                set({ profile, engine: "cycles", device: "auto", look: "cinematic", target: "cloud_package", resolution: "4k", samples: 1024, denoise: false, fps: null });
              else set({ profile });
            }}
          >
            <option value="custom">{t("render.profileCustom")}</option>
            <option value="preview">{t("render.profilePreview")}</option>
            <option value="final">{t("render.profileFinal")}</option>
          </Select>
          {gpuText ? <span className="text-[11px] text-muted">{gpuText}</span> : null}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <Field label={t("render.target")}>
            <Select value={settings.target} onChange={(e) => set({ target: e.target.value as RenderSettings["target"] })}>
              <option value="local">{t("render.targetLocal")}</option>
              <option value="cloud_package">{t("render.targetCloud")}</option>
            </Select>
          </Field>
          <Field label={t("render.look")}>
            <Select value={settings.look} onChange={(e) => set({ look: e.target.value as RenderSettings["look"] })}>
              <option value="scientific">{t("render.lookScientific")}</option>
              <option value="cinematic">{t("render.lookCinematic")}</option>
            </Select>
          </Field>
          <Field label={t("render.engine")}>
            <Select value={settings.engine} onChange={(e) => set({ engine: e.target.value as RenderSettings["engine"] })}>
              <option value="cycles">{t("render.engineCycles")}</option>
              <option value="eevee">{t("render.engineEevee")}</option>
            </Select>
          </Field>
          <Field label={t("render.device")}>
            <Select value={settings.device} disabled={settings.engine === "eevee"} onChange={(e) => set({ device: e.target.value as RenderSettings["device"] })}>
              <option value="auto">{t("render.deviceAuto")}</option>
              <option value="cpu">CPU</option>
              <option value="cuda">NVIDIA CUDA</option>
              <option value="optix">NVIDIA OptiX</option>
            </Select>
          </Field>
          <Field label={t("render.resolution")}>
            <Select value={settings.resolution} onChange={(e) => set({ resolution: e.target.value as RenderSettings["resolution"] })}>
              <option value="1080p">1080p (1920 × 1080)</option>
              <option value="2k">2K (2560 × 1440)</option>
              <option value="4k">4K (3840 × 2160)</option>
              <option value="custom">{t("render.custom")}</option>
            </Select>
          </Field>
          <Field label={t("render.output")}>
            <Select value={settings.still ? `still-${settings.output}` : settings.output} onChange={(e) => {
              const v = e.target.value;
              if (v.startsWith("still-")) set({ still: true, output: v.slice(6) as RenderSettings["output"] });
              else set({ still: false, output: v as RenderSettings["output"], transparent: v === "mp4" ? false : settings.transparent });
            }}>
              <option value="mp4">{t("render.out.mp4")}</option>
              <option value="png">{t("render.out.png")}</option>
              <option value="tiff">{t("render.out.tiff")}</option>
              <option value="still-png">{t("render.out.stillPng")}</option>
              <option value="still-tiff">{t("render.out.stillTiff")}</option>
            </Select>
          </Field>
          {settings.resolution === "custom" ? (
            <>
              <Field label={t("render.width")}>
                <TextInput type="number" min={16} max={7680} value={settings.width} onChange={(e) => set({ width: Math.round(Number(e.target.value)) })} />
              </Field>
              <Field label={t("render.height")}>
                <TextInput type="number" min={16} max={4320} value={settings.height} onChange={(e) => set({ height: Math.round(Number(e.target.value)) })} />
              </Field>
            </>
          ) : null}
          <Field label={t("render.samples")} hint={t("render.samplesHint")}>
            <TextInput type="number" min={1} max={4096} value={settings.samples} onChange={(e) => set({ samples: Math.max(1, Math.round(Number(e.target.value))) })} />
          </Field>
          <Field label={t("render.shading")}>
            <Select value={settings.shading} onChange={(e) => set({ shading: e.target.value as RenderSettings["shading"] })}>
              <option value="lit">{t("render.shade.lit")}</option>
              <option value="flat">{t("render.shade.flat")}</option>
            </Select>
          </Field>
          <Field label={t("render.shadows")}>
            <Select value={settings.shadows} disabled={settings.shading === "flat"} onChange={(e) => set({ shadows: e.target.value as RenderSettings["shadows"] })}>
              <option value="soft">{t("render.shadow.soft")}</option>
              <option value="hard">{t("render.shadow.hard")}</option>
              <option value="none">{t("render.shadow.none")}</option>
            </Select>
          </Field>
          <Field label={t("render.projection")}>
            <Select value={settings.projection} onChange={(e) => set({ projection: e.target.value as RenderSettings["projection"] })}>
              <option value="perspective">{t("render.proj.perspective")}</option>
              <option value="orthographic">{t("render.proj.orthographic")}</option>
            </Select>
          </Field>
          <Field label={t("render.antiAliasing")}>
            <Select value={settings.anti_aliasing} onChange={(e) => set({ anti_aliasing: e.target.value as RenderSettings["anti_aliasing"] })}>
              <option value="standard">{t("render.aa.standard")}</option>
              <option value="high">{t("render.aa.high")}</option>
              <option value="off">{t("render.aa.off")}</option>
            </Select>
          </Field>
        </div>
        <div className="flex items-center gap-2">
          <Toggle
            label={t("render.denoise")}
            checked={settings.denoise}
            disabled={settings.engine === "eevee"}
            onChange={(denoise) => {
              if (denoise && settings.profile !== "preview" && processing && processing.state !== "confirmed") setAsking(true);
              else set({ denoise });
            }}
          />
          {processing && settings.engine === "cycles" ? (
            <span className="text-[11px] text-muted">
              {t("render.denoisePolicy", { level: tCode("publication.level", processing.level), state: tCode("publication.state", processing.state) })}
            </span>
          ) : null}
        </div>
        {asking && processing && policy ? (
          <ApprovalDialog
            state={processing}
            entry={policy.entry}
            onClose={() => setAsking(false)}
            onApprove={(approval) => {
              edit((s) => ({ ...s, publication: withApproval(s.publication, approval) }));
              set({ denoise: true });
              setAsking(false);
            }}
          />
        ) : null}
        {anim.captions?.length ? <Toggle label={t("render.captions")} checked={settings.captions} onChange={(captions) => set({ captions })} /> : null}
        {settings.still ? null : (
          <Field label={t("render.startAt")} hint={t("render.startHint")}>
            <TextInput type="number" min={0} max={anim.duration} step={0.5} value={settings.start}
              onChange={(e) => set({ start: Math.max(0, Number(e.target.value) || 0) })} />
          </Field>
        )}
        {settings.profile !== "custom" ? <Notice tone="info">{t(settings.profile === "preview" ? "render.profilePreviewNote" : "render.profileFinalNote")}</Notice> : null}
        <Toggle label={t("render.transparent")} checked={settings.transparent} disabled={settings.output === "mp4"} onChange={(transparent) => set({ transparent })} />
        <p className="text-[11px] text-muted">
          {settings.still
            ? t("render.stillAt", { time: formatNumber(time, 4) })
            : t("render.frames", { frames, fps: anim.fps, duration: formatNumber(anim.duration, 4) })}
        </p>
        <p className="text-[11px] text-muted">{t("render.colorNote")}</p>
        {settings.look === "cinematic" ? <Notice tone="info">{t("render.lookNote")}</Notice> : null}
        {settings.engine === "eevee" ? <Notice tone="info">{t("render.eeveeNote")}</Notice> : null}
        {settings.engine === "cycles" && (settings.device === "cuda" || settings.device === "optix") ? (
          <p className="text-[11px] text-muted">{t("render.deviceNote")}</p>
        ) : null}
        {settings.target === "cloud_package" ? <Notice tone="info">{t("render.cloudNote")}</Notice> : null}
        {settings.projection === "orthographic" ? <p className="text-[11px] text-muted">{t("render.orthoNote")}</p> : null}
        {settings.denoise ? <Notice tone="warning">{t("render.denoiseNote")}</Notice> : null}
        {oddForMp4 ? <Notice tone="warning">{t("render.evenSize")}</Notice> : null}
        {error ? <Notice tone="error">{tError(error)}</Notice> : null}
        {started ? (
          <Notice tone="info">
            {t("render.started", { id: started })}{" "}
            <Link className="text-accent underline" href="/render">
              {t("render.openQueue")}
            </Link>
          </Notice>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t("common.close")}</Button>
          <Button variant="primary" disabled={busy || oddForMp4 || Boolean(started)} onClick={() => void start()}>
            {settings.target === "cloud_package" ? t("render.makePackage") : t("render.start")}
          </Button>
        </div>
      </div>
    </div>
  );
}
