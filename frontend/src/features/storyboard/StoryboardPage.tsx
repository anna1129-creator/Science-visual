"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge, Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { ApiError } from "@/lib/api/client";
import { papers, projects, storyboard as api } from "@/lib/api/endpoints";
import type { PaperEstimate, PaperResult, Shot, ShotKind, Storyboard, StoryboardExample } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";

const KINDS: ShotKind[] = ["intro", "coat", "etch_to_seed", "grow_fill", "remove_shell", "compare_materials", "compare_handedness", "note"];
const METALS = ["Au", "Ag", "Pd", "Pt"] as const;

/**
 * 논문 → 영상: ① 예시 줄거리나 논문 PDF(Claude)로 줄거리 얻기 → ② 장면 · 값 고치기 → ③ 장면 만들기(새 프로젝트) → 편집기에서 렌더.
 * 줄거리는 정해진 동작만 쓰고, 값마다 근거(논문 문장 · 그림에서 잼 · 가정)를 보여 준다.
 */
export function StoryboardPage() {
  const { t, tError } = useI18n();
  const router = useRouter();
  const [examples, setExamples] = useState<StoryboardExample[]>([]);
  const [board, setBoard] = useState<Storyboard | null>(null);
  const [checks, setChecks] = useState<PaperResult["storyboard_quotes"]>([]);
  const [draftId, setDraftId] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [estimate, setEstimate] = useState<PaperEstimate | null>(null);
  const [busy, setBusy] = useState<"" | "estimate" | "read" | "preview" | "make">("");
  const [error, setError] = useState<unknown>(null);
  const [preview, setPreview] = useState<{ duration: number; objects: number; warnings: { code: string; params: Record<string, unknown> }[] } | null>(null);

  useEffect(() => {
    api.examples().then(setExamples, setError);
  }, []);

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

  const draft = async () => {
    if (draftId) return draftId;
    const created = await projects.create(file?.name.replace(/\.pdf$/i, "") || t("story.draftName"));
    setDraftId(created.id);
    return created.id;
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
          <input type="file" accept="application/pdf" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setEstimate(null); }} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={!file || busy !== ""} onClick={() => void run("estimate", async () => setEstimate(await papers.estimate(await draft(), file!, "")))}>
              {busy === "estimate" ? t("paper.estimating") : t("paper.estimate")}
            </Button>
            <Button
              variant="primary"
              disabled={!estimate || busy !== ""}
              onClick={() =>
                void run("read", async () => {
                  const result = await papers.extract(await draft(), file!, "");
                  if (result.storyboard) {
                    setBoard(result.storyboard);
                    setChecks(result.storyboard_quotes);
                    setPreview(null);
                  } else setError(new Error(t("story.aiFailed", { reason: result.storyboard_error ?? "" })));
                })
              }
            >
              {busy === "read" ? t("paper.sending") : t("paper.send")}
            </Button>
          </div>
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
              <Select value={board.subject.material} onChange={(e) => change({ subject: { ...board.subject, material: e.target.value as Storyboard["subject"]["material"] } })}>
                {METALS.map((m) => (
                  <option key={m} value={m}>
                    {t(`chiral.choice.material.${m}`)}
                  </option>
                ))}
              </Select>
              <Select value={board.subject.handedness} onChange={(e) => change({ subject: { ...board.subject, handedness: e.target.value as "right" | "left" } })}>
                <option value="right">{t("chiral.choice.handedness.right")}</option>
                <option value="left">{t("chiral.choice.handedness.left")}</option>
              </Select>
            </div>
            <table className="w-full text-[11px]">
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
            </table>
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
                    {KINDS.map((k) => (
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
            <p className="text-[11px] text-muted">{t("story.kindHelp")}</p>
          </section>

          <section className="flex flex-wrap items-center gap-2">
            <Button disabled={busy !== ""} onClick={() => void run("preview", async () => setPreview(await api.preview(board)))}>
              {busy === "preview" ? t("story.checking") : t("story.check")}
            </Button>
            <Button
              variant="primary"
              disabled={busy !== ""}
              onClick={() =>
                void run("make", async () => {
                  const made = await api.project(board, draftId);
                  router.push(`/projects/${made.project_id}?panel=timeline`);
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
          <Notice tone="info">{t("story.renderNote")}</Notice>
        </>
      ) : null}
    </div>
  );
}
