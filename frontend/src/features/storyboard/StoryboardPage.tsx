"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { ApiError } from "@/lib/api/client";
import { url } from "@/lib/api/client";
import { papers, projects, renders, storyboard as api } from "@/lib/api/endpoints";
import type { Look, PaperEstimate, PaperResult, RenderSettings, Shot, ShotKind, Stage, StageShape, Storyboard, StoryboardExample, Variant, VideoStyle } from "@/lib/api/types";
import { AiTaskButton } from "@/features/costs/AiTaskButton";
import { CostApprovalDialog } from "@/features/costs/CostApprovalDialog";
import { projectGate, type PolicyGate } from "@/features/costs/policyGate";
import { isPdf, takePendingPdf } from "./pendingPdf";
import { AiCinematic } from "./AiCinematic";
import { ShotParts, StructureValues } from "./ComposedFields";
import { PaperAsk } from "@/features/papers/PaperAsk";
import { PaperLibrary } from "@/features/papers/PaperLibrary";
import type { PaperRead, PaperReadSummary } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";

const KINDS: ShotKind[] = ["intro", "coat", "etch_to_seed", "grow_fill", "remove_shell", "compare_materials", "compare_handedness",
  "grow_stages", "size_series", "compare_variants", "note"];
/** 조립 구조(논문에서 만든 구조)로 만들 수 있는 동작. 예전 정해진 모형은 KINDS. */
const COMPOSED_KINDS: ShotKind[] = ["intro", "add_parts", "remove_parts", "show_parts", "vary", "compare_materials", "compare_handedness",
  "size_series", "compare_variants", "note"];
const STAGE_SHAPES: StageShape[] = ["sphere", "cube", "octahedron", "rhombic_dodecahedron", "cuboctahedron", "rod", "final"];

/** "sphere 3, octahedron 38, final 85" ↔ 단계 목록. 모르는 모양은 뺀다. */
export function parseStages(text: string): Stage[] {
  return text.split(",").map((part) => part.trim().split(/\s+/)).flatMap(([shape, size]) =>
    (STAGE_SHAPES as string[]).includes(shape) ? [{ shape: shape as StageShape, size: Number(size) > 0 ? Number(size) : null }] : []);
}
export const stagesText = (stages: Stage[] = []) => stages.map((s) => (s.size ? `${s.shape} ${s.size}` : s.shape)).join(", ");

/** "L-GSH: left; D-GSH: right Au 85" ↔ 조건 목록. 바뀐 것: left/right, 금속, 숫자(크기 nm). */
export function parseVariants(text: string): Variant[] {
  return text.split(";").map((part) => part.split(":")).flatMap(([label, rest = ""]) => {
    const name = label.trim().slice(0, 60);
    if (!name) return [];
    const words = rest.trim().split(/\s+/).filter(Boolean);
    const hand = words.find((w) => w === "left" || w === "right") as Variant["handedness"] | undefined;
    const metal = words.find((w) => (METALS as readonly string[]).includes(w)) as Variant["material"] | undefined;
    const size = words.map(Number).find((v) => v > 0);
    return [{ label: name, handedness: hand ?? null, material: metal ?? null, size: size ?? null }];
  });
}
/** 글로 적는 칸: 치는 동안은 글 그대로 두고, 칸을 벗어나거나 Enter 를 누르면 값으로 바꾼다. */
function DraftInput({ value, onCommit }: { value: string; onCommit: (text: string) => void }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  return (
    <TextInput value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={() => onCommit(draft)}
      onKeyDown={(e) => { if (e.key === "Enter") onCommit(draft); }} />
  );
}

export const variantsText = (variants: Variant[] = []) =>
  variants.map((v) => `${v.label}: ${[v.handedness, v.material, v.size].filter((x) => x !== null && x !== undefined).join(" ")}`.trim()).join("; ");
const METALS = ["Au", "Ag", "Pd", "Pt"] as const;
const STYLES: VideoStyle[] = ["structure", "scientific", "cinematic"];
const STYLE_LOOK: Record<VideoStyle, Look> = { structure: "studio", scientific: "bright", cinematic: "cinematic" };

/** 방향 비교용 정지 화면(미리 보기 품질, 잡음 제거 + PREVIEW 표시). */
function previewStill(time: number, look: Look): RenderSettings {
  return {
    resolution: "custom", width: 640, height: 360, output: "png", still: true, time, fps: null, duration: null, samples: 24,
    shading: "lit", shadows: "soft", anti_aliasing: "standard", denoise: true, transparent: false, projection: "perspective",
    engine: "cycles", device: "auto", target: "local", look, captions: true, profile: "preview", start: 0,
  };
}

interface Made {
  style: VideoStyle;
  projectId: number;
  render: number | null;
  status: "idle" | "rendering" | "ready" | "failed";
}

/**
 * 논문 → 영상: ① 예시 줄거리나 논문 PDF(AI)로 줄거리 얻기 → ② 장면 · 값 고치기 → ③ 장면 만들기(새 프로젝트) → 편집기에서 렌더.
 * 줄거리는 정해진 동작만 쓰고, 값마다 근거(논문 문장 · 그림에서 잼 · 가정)를 보여 준다.
 */
export function StoryboardPage() {
  const { t, tError } = useI18n();
  const router = useRouter();
  const [examples, setExamples] = useState<StoryboardExample[]>([]);
  const [board, setBoard] = useState<Storyboard | null>(null);
  const [checks, setChecks] = useState<PaperResult["storyboard_quotes"]>([]);
  const [draftId, setDraftIdState] = useState<number | null>(null);
  const draftRef = useRef<number | null>(null);
  const setDraftId = (id: number | null) => {
    draftRef.current = id;
    setDraftIdState(id);
  };
  const [gate, setGate] = useState<PolicyGate | null>(null);
  const [previous, setPrevious] = useState<{ sha: string; read: PaperReadSummary } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [estimate, setEstimate] = useState<PaperEstimate | null>(null);
  const [busy, setBusy] = useState<"" | "estimate" | "read" | "preview" | "make">("");
  const [error, setError] = useState<unknown>(null);
  const [preview, setPreview] = useState<{ duration: number; objects: number; warnings: { code: string; params: Record<string, unknown> }[] } | null>(null);
  const [styles, setStyles] = useState<VideoStyle[]>([...STYLES]);
  const [made, setMade] = useState<Made[]>([]);
  const [costAsk, setCostAsk] = useState(false);
  const [aiResult, setAiResult] = useState<{ task: string; result: Record<string, unknown> } | null>(null);

  const fileRef = useRef<File | null>(null);
  const readPaper = (jobId: number) =>
    void run("read", async () => {
      const result = await papers.extract(await draft(), fileRef.current!, "", jobId);
      if (result.storyboard) {
        setBoard(result.storyboard);
        setChecks(result.storyboard_quotes);
        setPreview(null);
      } else setError(new Error(t("story.aiFailed", { reason: result.storyboard_error ?? "" })));
    });

  const stillTime = (b: Storyboard) => {
    let start = 0;
    let best = { start: 0, length: 0 };
    for (const s of b.shots) {
      if (s.duration > best.length) best = { start, length: s.duration };
      start += s.duration;
    }
    return Math.round((best.start + best.length * 0.6) * 100) / 100;
  };

  const renderStill = async (item: Made) => {
    setMade((list) => list.map((m) => (m.projectId === item.projectId ? { ...m, status: "rendering" } : m)));
    try {
      const look = (await projects.get(item.projectId)).scene.view.look ?? STYLE_LOOK[item.style];  // 시네마틱은 서버가 고른 다큐 배경 틀
      const job = await renders.start(item.projectId, previewStill(stillTime(board!), look));
      let status = job.render.status;
      while (status === "processing") {
        await new Promise((r) => setTimeout(r, 4000));
        status = (await renders.get(job.render.id)).status;
      }
      setMade((list) => list.map((m) => (m.projectId === item.projectId ? { ...m, render: job.render.id, status: status === "ready" ? "ready" : "failed" } : m)));
    } catch (e) {
      setError(e);
      setMade((list) => list.map((m) => (m.projectId === item.projectId ? { ...m, status: "failed" } : m)));
    }
  };

  useEffect(() => {
    api.examples().then(setExamples, setError);
    const fromUrl = Number(new URLSearchParams(window.location.search).get("project"));
    if (Number.isInteger(fromUrl) && fromUrl > 0) setDraftId(fromUrl);
    const handed = takePendingPdf();
    if (handed) void choose(handed);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async <T,>(what: typeof busy, job: () => Promise<T>): Promise<T | undefined> => {
    setBusy(what);
    setError(null);
    try {
      return await job();
    } catch (e) {
      setError(e);
      return undefined;
    } finally {
      setBusy("");
    }
  };

  const draft = async (name?: string) => {
    if (draftRef.current) return draftRef.current;
    const created = await projects.create((name ?? file?.name ?? "").replace(/\.pdf$/i, "") || t("story.draftName"));
    setDraftId(created.id);
    return created.id;
  };

  /** PDF 를 고르면 바로 요금을 세고(무료) 확인 창을 띄운다. 돈이 드는 일은 승인해야만 한다. */
  const choose = async (picked: File | null) => {
    fileRef.current = picked;
    setFile(picked);
    setEstimate(null);
    setGate(null);
    if (!picked) return;
    if (!isPdf(picked)) {
      setError(new Error(t("story.notPdf")));
      return;
    }
    await askCost(picked);
  };

  const askCost = (picked: File) =>
    run("estimate", async () => {
      const id = await draft(picked.name);
      const est = await papers.estimate(id, picked, "");
      setEstimate(est);
      setGate(await projectGate(id, "ai_text_assist"));
      if (est.cost_job.job_status === "approved") readPaper(est.cost_job.id);
      else if (est.previous_read && est.sha256) setPrevious({ sha: est.sha256, read: est.previous_read }); // 이미 읽은 논문: 먼저 무료로 다시 쓸지 묻는다
      else setCostAsk(true);
    });

  /** 보관함의 읽기 결과로 줄거리 불러오기(돈이 들지 않음). */
  const useRead = (read: PaperRead) => {
    setPrevious(null);
    if (read.result.storyboard) {
      setBoard(read.result.storyboard);
      setChecks(read.result.storyboard_quotes ?? []);
      setPreview(null);
    } else setError(new Error(t("story.aiFailed", { reason: read.result.storyboard_error ?? "" })));
  };

  const change = (patch: Partial<Storyboard>) => {
    setBoard((b) => (b ? { ...b, ...patch } : b));
    setPreview(null);
  };
  const changeShot = (index: number, patch: Partial<Shot>) => change({ shots: board!.shots.map((s, i) => (i === index ? { ...s, ...patch } : s)) });
  const moveShot = (index: number, by: number) => {
    const shots = [...board!.shots];
    const [shot] = shots.splice(index, 1);
    shots.splice(Math.max(0, Math.min(shots.length, index + by)), 0, shot);
    change({ shots });
  };
  const total = board ? board.shots.reduce((sum, s) => sum + s.duration, 0) : 0;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 p-4 text-[12px]">
      <div>
        <h1 className="text-[18px] font-semibold">{t("story.title")}</h1>
        <p className="text-muted">{t("story.about")}</p>
      </div>

      <section className="grid gap-3 rounded border border-line p-3 md:grid-cols-2">
        <div className="flex flex-col gap-2">
          <h2 className="font-semibold">{t("story.fromExample")}</h2>
          <Select
            value=""
            onChange={(e) => {
              const found = examples.find((x) => x.id === e.target.value);
              if (found) {
                setBoard(structuredClone(found.storyboard));
                setChecks([]);
                setPreview(null);
              }
            }}
          >
            <option value="">{t("story.chooseExample")}</option>
            {examples.map((x) => (
              <option key={x.id} value={x.id}>
                {x.storyboard.title}
              </option>
            ))}
          </Select>
          <p className="text-[11px] text-muted">{t("story.exampleNote")}</p>
        </div>
        <div className="flex flex-col gap-2">
          <h2 className="font-semibold">{t("story.fromPaper")}</h2>
          <label
            className={`flex cursor-pointer flex-col items-center justify-center gap-1 rounded border-2 border-dashed p-5 text-center ${dragging ? "border-accent bg-accent/10" : "border-line"}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              void choose(e.dataTransfer.files?.[0] ?? null);
            }}
          >
            <span className="text-[13px] font-semibold">{file ? file.name : t("story.dropPdf")}</span>
            <span className="text-[11px] text-muted">{busy === "estimate" ? t("paper.estimating") : busy === "read" ? t("paper.sending") : t("story.dropHint")}</span>
            <input type="file" accept="application/pdf,.pdf" className="hidden" onChange={(e) => {
              const picked = e.target.files?.[0] ?? null;
              e.target.value = "";
              void choose(picked);
            }} />
          </label>
          {file && !busy && !board ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => void (estimate ? (estimate.cost_job.job_status === "approved" ? readPaper(estimate.cost_job.id) : setCostAsk(true)) : askCost(file))}>
                {t("paper.send")}
              </Button>
            </div>
          ) : null}
          {previous ? (
            <Notice tone="info">
              <div>{t("paper.previous", { date: previous.read.created_at.slice(0, 16).replace("T", " "), values: previous.read.values_count })}</div>
              <div className="mt-1 flex flex-wrap gap-2">
                <Button variant="primary" onClick={() => void run("read", async () => useRead(await papers.read(previous.sha, previous.read.id)))}>
                  {t("paper.loadPrevious")}
                </Button>
                <Button onClick={() => { setPrevious(null); setCostAsk(true); }}>{t("paper.readAgain")}</Button>
              </div>
            </Notice>
          ) : null}
          <details className="rounded border border-line p-2">
            <summary className="cursor-pointer text-[12px] font-medium">{t("paper.library")}</summary>
            <div className="mt-2">
              <PaperLibrary onUse={useRead} />
            </div>
          </details>
          {costAsk && estimate ? (
            <CostApprovalDialog
              gate={gate}
              job={estimate.cost_job}
              onClose={() => setCostAsk(false)}
              onApproved={(job) => {
                setCostAsk(false);
                setGate(null);
                setEstimate({ ...estimate, cost_job: job });
                readPaper(job.id);
              }}
            />
          ) : null}
          {estimate ? (
            <p className="text-[11px] text-muted">
              {t("paper.estimateText", { model: estimate.model, pages: estimate.pages, tokens: estimate.input_tokens.toLocaleString(), cost: estimate.max_cost_usd?.toFixed(2) ?? "?" })}
            </p>
          ) : null}
          <p className="text-[11px] text-muted">{t("story.paperNote")}</p>
          {error instanceof ApiError && error.code === "publication_not_confirmed" && draftId ? (
            <Notice tone="warning">
              {t("story.needVenue")}{" "}
              <a className="text-accent underline" href={`/projects/${draftId}?panel=publication`}>
                {t("story.openVenue")}
              </a>
            </Notice>
          ) : null}
        </div>
      </section>

      {error && !(error instanceof ApiError && error.code === "publication_not_confirmed") ? <Notice tone="error">{tError(error)}</Notice> : null}

      {board ? (
        <>
          <section className="flex flex-col gap-2 rounded border border-line p-3">
            <h2 className="font-semibold">{t("story.subject")}</h2>
            <div className="grid gap-2 md:grid-cols-2">
              <Field label={t("story.videoTitle")}>
                <TextInput value={board.title} maxLength={160} onChange={(e) => change({ title: e.target.value })} />
              </Field>
              <Field label={t("story.reference")}>
                <TextInput value={board.reference} maxLength={300} onChange={(e) => change({ reference: e.target.value })} />
              </Field>
            </div>
            <div className="flex flex-wrap gap-2">
              <Badge tone="info">{t(`chiral.model.${board.subject.model}`)}</Badge>
              {board.subject.composed?.name ? <span>{board.subject.composed.name}</span> : null}
              {board.subject.composed ? null : <Select value={board.subject.material} onChange={(e) => change({ subject: { ...board.subject, material: e.target.value as Storyboard["subject"]["material"] } })}>
                {METALS.map((m) => (
                  <option key={m} value={m}>
                    {t(`chiral.choice.material.${m}`)}
                  </option>
                ))}
              </Select>}
              <Select value={board.subject.handedness} onChange={(e) => change({ subject: { ...board.subject, handedness: e.target.value as "right" | "left" } })}>
                <option value="right">{t("chiral.choice.handedness.right")}</option>
                <option value="left">{t("chiral.choice.handedness.left")}</option>
              </Select>
            </div>
            {board.subject.composed ? (
              <StructureValues structure={board.subject.composed} onChange={(composed) => change({ subject: { ...board.subject, composed } })} />
            ) : <table className="w-full text-[11px]">
              <thead>
                <tr className="text-left text-muted">
                  <th>{t("paper.colField")}</th>
                  <th>{t("paper.colValue")}</th>
                  <th>{t("paper.colBasis")}</th>
                  <th>{t("paper.colQuote")}</th>
                </tr>
              </thead>
              <tbody>
                {board.subject.params.map((p, i) => {
                  const check = checks.find((c) => c.name === p.name);
                  return (
                    <tr key={i} className="border-t border-line align-top">
                      <td>{t(`chiral.field.${p.name}` as never) || p.name}</td>
                      <td className="w-24">
                        <TextInput
                          type="number"
                          value={p.value}
                          onChange={(e) =>
                            change({ subject: { ...board.subject, params: board.subject.params.map((q, k) => (k === i ? { ...q, value: Number(e.target.value), basis: "assumed" } : q)) } })
                          }
                        />
                      </td>
                      <td>
                        {t(`story.basis.${p.basis}`)}
                        {p.page ? ` · p.${p.page}` : ""}
                      </td>
                      <td>
                        {check ? <Badge tone={check.verified ? "ok" : "warn"}>{check.verified ? t("paper.verified", { page: check.verified_page ?? "?" }) : t("paper.quoteUnverified")}</Badge> : null}{" "}
                        {p.quote ? <span className="text-muted">“{p.quote}”</span> : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>}
            <p className="text-[11px] text-muted">{t("story.valueNote")}</p>
          </section>

          <section className="flex flex-col gap-2 rounded border border-line p-3">
            <div className="flex items-center gap-2">
              <h2 className="font-semibold">{t("story.shots", { count: board.shots.length, seconds: formatNumber(total, 3) })}</h2>
              <Button className="ml-auto" disabled={board.shots.length >= 20} onClick={() => change({ shots: [...board.shots, { kind: "note", duration: 3, title: t("story.newShot"), subtitle: "", metal: null, metals: [], amount: null, page: null, quote: "" }] })}>
                {t("story.addShot")}
              </Button>
            </div>
            {board.shots.map((s, i) => (
              <div key={i} className="grid grid-cols-2 gap-2 rounded border border-line p-2 md:grid-cols-6">
                <Field label={`${i + 1}. ${t("story.kind")}`}>
                  <Select value={s.kind} onChange={(e) => changeShot(i, { kind: e.target.value as ShotKind })}>
                    {(board.subject.model === "composed" ? COMPOSED_KINDS : KINDS).map((k) => (
                      <option key={k} value={k}>
                        {t(`story.kind.${k}`)}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("story.seconds")}>
                  <TextInput type="number" min={1} max={30} step={0.5} value={s.duration} onChange={(e) => changeShot(i, { duration: Math.min(30, Math.max(1, Number(e.target.value) || 1)) })} />
                </Field>
                <div className="col-span-2">
                  <Field label={t("timeline.captionTitle")}>
                    <TextInput value={s.title} maxLength={120} onChange={(e) => changeShot(i, { title: e.target.value })} />
                  </Field>
                </div>
                <div className="col-span-2">
                  <Field label={t("timeline.captionSubtitle")}>
                    <TextInput value={s.subtitle} maxLength={240} onChange={(e) => changeShot(i, { subtitle: e.target.value })} />
                  </Field>
                </div>
                {s.kind === "grow_fill" ? (
                  <Field label={t("story.metal")}>
                    <Select value={s.metal ?? ""} onChange={(e) => changeShot(i, { metal: (e.target.value || null) as Shot["metal"] })}>
                      <option value="">—</option>
                      {METALS.map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </Select>
                  </Field>
                ) : null}
                {s.kind === "compare_materials" ? (
                  <Field label={t("story.metals")}>
                    <TextInput value={s.metals.join(", ")} onChange={(e) => changeShot(i, { metals: e.target.value.split(/[,\s]+/).filter((m): m is (typeof METALS)[number] => (METALS as readonly string[]).includes(m)) })} />
                  </Field>
                ) : null}
                {s.kind === "grow_stages" ? (
                  <div className="col-span-2 md:col-span-6">
                    <Field label={t("story.stages")} hint={t("story.stagesHint")}>
                      <DraftInput value={stagesText(s.stages)} onCommit={(v) => changeShot(i, { stages: parseStages(v) })} />
                    </Field>
                  </div>
                ) : null}
                {s.kind === "size_series" ? (
                  <div className="col-span-2">
                    <Field label={t("story.sizes")}>
                      <DraftInput value={(s.sizes ?? []).join(", ")} onCommit={(v) => changeShot(i, { sizes: v.split(/[,\s]+/).map(Number).filter((n) => n > 0).slice(0, 5) })} />
                    </Field>
                  </div>
                ) : null}
                {s.kind === "compare_variants" ? (
                  <div className="col-span-2 md:col-span-6">
                    <Field label={t("story.variants")} hint={t("story.variantsHint")}>
                      <DraftInput value={variantsText(s.variants)} onCommit={(v) => changeShot(i, { variants: parseVariants(v).slice(0, 4) })} />
                    </Field>
                  </div>
                ) : null}
                {board.subject.composed ? (
                  <ShotParts shot={s} structure={board.subject.composed} onChange={(patch) => changeShot(i, patch)} />
                ) : null}
                {s.kind === "coat" || s.kind === "etch_to_seed" ? (
                  <Field label={t(s.kind === "coat" ? "story.shellNm" : "story.seedNm")}>
                    <TextInput type="number" min={1} value={s.amount ?? ""} onChange={(e) => changeShot(i, { amount: Number(e.target.value) > 0 ? Number(e.target.value) : null })} />
                  </Field>
                ) : null}
                <div className="flex items-end gap-1 md:col-span-3">
                  <Button disabled={i === 0} onClick={() => moveShot(i, -1)}>↑</Button>
                  <Button disabled={i === board.shots.length - 1} onClick={() => moveShot(i, 1)}>↓</Button>
                  <Button disabled={board.shots.length <= 1} onClick={() => change({ shots: board.shots.filter((_, k) => k !== i) })}>{t("timeline.captionRemove")}</Button>
                </div>
              </div>
            ))}
            <p className="text-[11px] text-muted">{t(board.subject.composed ? "story.kindHelpComposed" : "story.kindHelp")}</p>
          </section>

          <section className="flex flex-wrap items-center gap-2">
            <Button disabled={busy !== ""} onClick={() => void run("preview", async () => setPreview(await api.preview(board)))}>
              {busy === "preview" ? t("story.checking") : t("story.check")}
            </Button>
            <span className="text-muted">{t("story.styles")}</span>
            {STYLES.map((s) => (
              <label key={s} className="flex items-center gap-1">
                <input type="checkbox" checked={styles.includes(s)} onChange={(e) => setStyles((list) => (e.target.checked ? [...list, s] : list.filter((x) => x !== s)))} />
                {t(`story.style.${s}`)}
              </label>
            ))}
            <Button
              variant="primary"
              disabled={busy !== "" || styles.length === 0}
              onClick={() =>
                void run("make", async () => {
                  const out: Made[] = [];
                  for (const [i, style] of STYLES.filter((s) => styles.includes(s)).entries()) {
                    const res = await api.project({ ...board, style }, i === 0 ? draftId : null);
                    out.push({ style, projectId: res.project_id, render: null, status: "idle" });
                  }
                  setDraftId(null);
                  if (out.length === 1) router.push(`/projects/${out[0].projectId}?panel=timeline`);
                  else setMade(out);
                })
              }
            >
              {busy === "make" ? t("story.making") : t("story.make")}
            </Button>
            {preview ? (
              <span className="text-muted">
                {t("story.checked", { seconds: formatNumber(preview.duration, 3), objects: preview.objects })}
                {preview.warnings.map((w) => ` · ${t(`issue.${w.code}` as never, w.params as never)}`).join("")}
              </span>
            ) : null}
          </section>
          {made.length ? (
            <section className="flex flex-col gap-2 rounded border border-line p-3">
              <div className="flex items-center gap-2">
                <h2 className="font-semibold">{t("story.compare")}</h2>
                <Button className="ml-auto" disabled={made.some((m) => m.status === "rendering")} onClick={() => void (async () => {
                  for (const m of made) await renderStill(m);
                })()}>
                  {t("story.renderAll")}
                </Button>
              </div>
              <p className="text-[11px] text-muted">{t("story.compareNote")}</p>
              <div className="grid gap-2 md:grid-cols-3">
                {made.map((m) => (
                  <div key={m.projectId} className="flex flex-col gap-1 rounded border border-line p-2">
                    <div className="font-medium">{t(`story.style.${m.style}`)}</div>
                    {m.status === "ready" && m.render ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={url(`/renders/${m.render}/files/image.png`)} alt={t(`story.style.${m.style}`)} className="w-full rounded" />
                    ) : (
                      <div className="flex aspect-video items-center justify-center rounded bg-black/20 text-[11px] text-muted">
                        {m.status === "rendering" ? t("story.rendering") : m.status === "failed" ? t("story.renderFailed") : t("story.noStill")}
                      </div>
                    )}
                    <div className="flex gap-1">
                      <Button disabled={m.status === "rendering"} onClick={() => void renderStill(m)}>{t("story.renderOne")}</Button>
                      <a className="self-center text-accent underline" href={`/projects/${m.projectId}?panel=timeline`}>{t("story.open")}</a>
                    </div>
                    {m.style === "cinematic" ? <AiCinematic projectId={m.projectId} storyboard={{ ...board, style: "cinematic" }} /> : null}
                  </div>
                ))}
              </div>
            </section>
          ) : null}
          <PaperAsk projectId={draft} file={file} />
          <section className="flex flex-col gap-2 rounded border border-line p-3">
            <h2 className="font-semibold">{t("ai.claudeTitle")}</h2>
            <p className="text-[11px] text-muted">{t("ai.claudeAbout")}</p>
            <div className="flex flex-wrap gap-2">
              <AiTaskButton projectId={draft} task="narration" label={t("ai.narration")}
                payload={{ shots: board.shots.map((s, i) => ({ shot: i + 1, title: s.title, subtitle: s.subtitle })) }}
                onResult={(r) => setAiResult({ task: "narration", result: r })} />
              <AiTaskButton projectId={draft} task="accuracy_check" label={t("ai.accuracy")} payload={{ storyboard: board }} file={file} disabled={!file}
                onResult={(r) => setAiResult({ task: "accuracy_check", result: r })} />
              <AiTaskButton projectId={draft} task="summary" label={t("ai.summary")} payload={{}} file={file} disabled={!file}
                onResult={(r) => setAiResult({ task: "summary", result: r })} />
            </div>
            {!file ? <p className="text-[11px] text-muted">{t("ai.needPdf")}</p> : null}
            {aiResult?.task === "narration" ? (
              <div className="flex flex-col gap-1">
                {((aiResult.result.lines as { shot: number; text: string }[]) ?? []).map((l) => <div key={l.shot}>#{l.shot} {l.text}</div>)}
                <div>
                  <Button onClick={() => change({ shots: board.shots.map((s, i) => {
                    const line = ((aiResult.result.lines as { shot: number; text: string }[]) ?? []).find((l) => l.shot === i + 1);
                    return line ? { ...s, subtitle: line.text.slice(0, 240) } : s;
                  }) })}>{t("ai.useNarration")}</Button>
                </div>
              </div>
            ) : null}
            {aiResult?.task === "accuracy_check" ? (
              <ul className="list-disc pl-5 text-[11px]">
                <li>{t("ai.verdict", { verdict: String(aiResult.result.verdict ?? "") })}</li>
                {((aiResult.result.issues as { target: string; problem: string; severity: string; suggestion: string; verified: boolean; verified_page: number | null }[]) ?? []).map((i, k) => (
                  <li key={k}>[{i.severity}] {i.target}: {i.problem} → {i.suggestion} {i.verified ? t("paper.verified", { page: i.verified_page ?? "?" }) : t("paper.quoteUnverified")}</li>
                ))}
              </ul>
            ) : null}
            {aiResult?.task === "summary" ? (
              <div className="flex flex-col gap-1 text-[11px]">
                <p>{String(aiResult.result.summary ?? "")}</p>
                {((aiResult.result.concepts as { text: string; verified: boolean }[]) ?? []).map((c, k) => <div key={k}>• {c.text} {c.verified ? "✓" : ""}</div>)}
              </div>
            ) : null}
          </section>
          <Notice tone="info">{t("story.renderNote")}</Notice>
        </>
      ) : null}
    </div>
  );
}
