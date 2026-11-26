"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import { simStudio as api } from "@/lib/api/endpoints";
import { AiTaskButton } from "@/features/costs/AiTaskButton";
import { editorGate } from "@/features/costs/policyGate";
import { sci, useSimSelection, type SimModel, type SimParam, type SimRun } from "./simTypes";

const GROUPS: SimParam["group"][] = ["physics", "initial", "boundary", "numerics"];

/**
 * 왼쪽 '계산' 칸: 모델 고르기 → 물리 모델 · 초기 조건 · 경계 조건 · 계산 설정(단위 · 범위) → 조건 확인 → 실행(이 컴퓨터, 무료).
 * 실행 기록마다 검증 결과(통과 · 실패)를 보여 준다. AI 는 논문에서 조건 값을 찾아 주기만 하고(쪽 · 인용), 계산은 엔진이 한다.
 */
export function SimPanel({ projectId }: { projectId: number }) {
  const { t, tError } = useI18n();
  const { runId, setRun } = useSimSelection();
  const [models, setModels] = useState<SimModel[]>([]);
  const [modelId, setModelId] = useState("diffusion2d");
  const [values, setValues] = useState<Record<string, number | string>>({});
  const [plan, setPlan] = useState<Record<string, unknown> | null>(null);
  const [runs, setRuns] = useState<SimRun[]>([]);
  const [pdf, setPdf] = useState<File | null>(null);
  const [found, setFound] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<unknown>(null);
  const model = models.find((m) => m.id === modelId) ?? null;

  const refresh = useCallback(async () => setRuns(await api.runs(projectId)), [projectId]);
  useEffect(() => {
    api.models().then(setModels, setError);
    refresh().catch(setError);
  }, [refresh]);
  useEffect(() => {
    if (!runs.some((r) => r.status === "running")) return;
    const timer = window.setInterval(() => void refresh().catch(() => undefined), 1500);
    return () => window.clearInterval(timer);
  }, [runs, refresh]);
  useEffect(() => {
    if (model) setValues(Object.fromEntries(model.params.map((p) => [p.name, p.default])));
    setPlan(null);
  }, [model]);

  const check = async () => {
    setError(null);
    try {
      setPlan((await api.check(projectId, modelId, values)).plan);
    } catch (e) {
      setError(e);
      setPlan(null);
    }
  };
  const start = async () => {
    setError(null);
    try {
      const run = await api.run(projectId, modelId, values);
      setRun(run.id);
      await refresh();
    } catch (e) {
      setError(e);
    }
  };

  const field = (p: SimParam) => (
    <label key={p.name} className="flex items-center gap-1">
      <span className="w-28 shrink-0 truncate text-muted" title={p.name}>{t(`sim.param.${p.name}` as never)}</span>
      {p.kind === "choice" ? (
        <Select value={String(values[p.name] ?? p.default)} onChange={(e) => { setValues((v) => ({ ...v, [p.name]: e.target.value })); setPlan(null); }}>
          {p.choices!.map((c) => <option key={c} value={c}>{t(`sim.choice.${c}` as never)}</option>)}
        </Select>
      ) : (
        <TextInput className="num" value={String(values[p.name] ?? "")} onChange={(e) => { setValues((v) => ({ ...v, [p.name]: e.target.value })); setPlan(null); }}
          title={`${p.min} ~ ${p.max}`} />
      )}
      <span className="w-14 shrink-0 text-[10px] text-muted">{p.unit}</span>
    </label>
  );

  return (
    <div className="flex flex-col gap-2 p-2 text-[12px]">
      <div className="flex flex-col gap-1">
        {models.map((m) => (
          <button key={m.id} type="button" onClick={() => setModelId(m.id)}
            className={`rounded border p-2 text-left ${m.id === modelId ? "border-accent bg-panel-2" : "border-line hover:bg-panel-2"}`}>
            <div className="font-semibold">{t(`sim.model.${m.id}` as never)}</div>
            <div className="text-[11px] text-muted">{t(`sim.model.${m.id}About` as never)}</div>
            <div className="text-[10px] text-muted">{m.engine}</div>
          </button>
        ))}
      </div>
      {model ? GROUPS.map((g) => {
        const list = model.params.filter((p) => p.group === g);
        return list.length ? (
          <div key={g} className="flex flex-col gap-1">
            <div className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t(`sim.group.${g}`)}</div>
            {list.map(field)}
          </div>
        ) : null;
      }) : null}
      <div className="flex gap-1">
        <Button onClick={() => void check()}>{t("sim.check")}</Button>
        <Button variant="primary" onClick={() => void start()}>{t("sim.run")}</Button>
      </div>
      {plan ? (
        <Notice tone="info">
          <div className="num text-[11px]">
            {Object.entries(plan).filter(([k]) => k !== "warnings").map(([k, v]) => `${t(`sim.plan.${k}` as never)} ${typeof v === "number" ? sci(v) : String(v)}`).join(" · ")}
          </div>
          {((plan.warnings as { code: string; params: Record<string, unknown> }[]) ?? []).map((w, i) => <div key={i} className="text-warn">{t(`issue.${w.code}` as never, w.params as never)}</div>)}
        </Notice>
      ) : null}
      <p className="text-[11px] text-muted">{t("sim.runNote")}</p>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}

      <details className="rounded border border-line p-2">
        <summary className="cursor-pointer font-medium">{t("sim.ai")}</summary>
        <div className="mt-1 flex flex-col gap-1">
          <p className="text-[11px] text-muted">{t("sim.aiNote")}</p>
          <input type="file" accept="application/pdf,.pdf" onChange={(e) => setPdf(e.target.files?.[0] ?? null)} />
          <AiTaskButton projectId={async () => projectId} task="sim_conditions" label={t("sim.aiButton")} payload={{ model: modelId }} file={pdf} disabled={!pdf}
            gateFor={() => editorGate("ai_text_assist")} onResult={setFound} />
          {found ? (
            <div className="flex flex-col gap-1 text-[11px]">
              <div>{t("sim.aiModel", { model: String(found.model) })}</div>
              {((found.params as { name: string; value: number | null; unit: string; page: number | null; quote: string; verified?: boolean; verified_page?: number | null }[]) ?? []).map((p, i) => {
                const target = model?.params.find((q) => q.name === p.name);
                return (
                  <div key={i} className="flex flex-wrap items-center gap-1 border-t border-line pt-1">
                    <b>{p.name}</b> = {p.value === null ? "—" : `${p.value} ${p.unit}`}
                    {p.quote ? (p.verified ? <Badge tone="ok">{t("paper.verified", { page: p.verified_page ?? "?" })}</Badge> : <Badge tone="warn">{t("paper.quoteUnverified")}</Badge>) : null}
                    {target && p.value !== null ? (
                      <Button className="ml-auto" onClick={() => setValues((v) => ({ ...v, [p.name]: p.value as number }))}>
                        {target.unit === p.unit ? t("dv.apply") : t("sim.applyUnit", { unit: target.unit })}
                      </Button>
                    ) : null}
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      </details>

      <div className="flex flex-col gap-1">
        <div className="text-[11px] font-semibold tracking-wide text-muted uppercase">{t("sim.runs")}</div>
        {runs.length === 0 ? <p className="text-muted">{t("sim.noRuns")}</p> : null}
        {runs.map((r) => (
          <button key={r.id} type="button" onClick={() => setRun(r.id)}
            className={`flex flex-col gap-0.5 rounded border p-1.5 text-left ${r.id === runId ? "border-accent" : "border-line"}`}>
            <div className="flex items-center gap-1">
              <span className="font-medium">{t(`sim.model.${r.model}` as never)}</span>
              {r.status === "running" ? <Badge tone="info">{t("sim.running", { pct: Math.round(r.progress * 100) })}</Badge> : null}
              {r.status === "failed" ? <Badge tone="err">{t("sim.failed")}</Badge> : null}
              {r.status === "done" ? <Badge tone={r.passed ? "ok" : "warn"}>{r.passed ? t("sim.passed") : t("sim.notPassed")}</Badge> : null}
            </div>
            <span className="num text-[10px] text-muted">{r.created_at.replace("T", " ").slice(0, 19)} · {r.engine}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
