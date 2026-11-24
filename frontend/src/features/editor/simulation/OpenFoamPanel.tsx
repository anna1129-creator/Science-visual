"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, Button, Field, Notice, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { datasets as datasetApi, simulations } from "@/lib/api/endpoints";
import type { CavityParams, Dataset, Simulation, SimulationEngine, SimulationPlan } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";

const POLL_MS = 2000;
const DEFAULTS: CavityParams = { lid_velocity: 1, viscosity: 0.01, cells: 20, end_time: 0.5, write_interval: 0.1 };
const FIELDS: [keyof CavityParams, string][] = [
  ["lid_velocity", "m/s"],
  ["viscosity", "m²/s"],
  ["cells", "N × N"],
  ["end_time", "s"],
  ["write_interval", "s"],
];

/** OpenFOAM: 결과 케이스를 시각별 VTU · 시계열로, 덮개 구동 공동 계산 실행(WSL). */
export function OpenFoamPanel({ projectId, datasets, refresh, addWhenReady }: {
  projectId: number;
  datasets: Dataset[];
  refresh: () => Promise<void>;
  addWhenReady: (id: number) => void;
}) {
  const { t, tCode, tError } = useI18n();
  const [engine, setEngine] = useState<SimulationEngine | null>(null);
  const [params, setParams] = useState<CavityParams>(DEFAULTS);
  const [texts, setTexts] = useState<Record<string, string>>(Object.fromEntries(FIELDS.map(([k]) => [k, String(DEFAULTS[k])])));
  const [plan, setPlan] = useState<SimulationPlan | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [running, setRunning] = useState<Simulation | null>(null);
  const [splitting, setSplitting] = useState<Record<number, number[]>>({});
  const splitRef = useRef(splitting);
  splitRef.current = splitting;

  useEffect(() => {
    void simulations.engine().then(setEngine, () => undefined);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      simulations.plan(params).then((p) => (setPlan(p), setError(null)), (e) => (setPlan(null), setError(e)));
    }, 300);
    return () => window.clearTimeout(timer);
  }, [params]);

  useEffect(() => {
    if (!running || running.status !== "processing") return;
    const timer = window.setInterval(async () => {
      const next = await simulations.get(running.id);
      setRunning(next);
      if (next.status === "ready" && next.dataset_id) {
        addWhenReady(next.dataset_id);
        await refresh();
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, addWhenReady, refresh]);

  useEffect(() => {
    const pending = Object.entries(splitting);
    if (!pending.length) return;
    const done = pending.filter(([, ids]) => ids.every((id) => datasets.find((d) => d.id === id && d.status !== "processing")));
    if (!done.length) return;
    const next = { ...splitRef.current };
    for (const [source] of done) delete next[Number(source)];
    setSplitting(next);
  }, [datasets, splitting]);

  const setField = (key: keyof CavityParams, text: string) => {
    setTexts((s) => ({ ...s, [key]: text }));
    const value = Number(text);
    if (Number.isFinite(value) && value > 0) setParams((p) => ({ ...p, [key]: key === "cells" ? Math.round(value) : value }));
  };
  const start = async () => {
    setError(null);
    try {
      const res = await simulations.start(projectId, params);
      setRunning(res.simulation);
      await refresh();
    } catch (e) {
      setError(e);
    }
  };
  const split = async (dataset: Dataset) => {
    setError(null);
    try {
      const jobs = await datasetApi.foamSplit(dataset.id);
      setSplitting((s) => ({ ...s, [dataset.id]: jobs.map((j) => j.dataset.id) }));
      await refresh();
    } catch (e) {
      setError(e);
    }
  };
  const cases = datasets.filter((d) => d.format === "zip" && d.status === "ready" && d.meta?.foam);

  return (
    <section className="flex flex-col gap-2 border-t border-line p-2 text-[12px]">
      <h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">OpenFOAM</h3>
      {cases.map((d) => (
        <div key={d.id} className="flex flex-col gap-1 rounded border border-line p-2">
          <div className="truncate font-medium">{d.filename}</div>
          <div className="num text-[11px] text-muted">{t("foam.times", { count: d.meta!.foam!.times.length, first: formatNumber(d.meta!.foam!.times[0] ?? 0), last: formatNumber(d.meta!.foam!.times.at(-1) ?? 0) })}</div>
          <Button disabled={Boolean(splitting[d.id])} onClick={() => void split(d)}>
            {splitting[d.id] ? t("foam.splitting") : t("foam.split")}
          </Button>
        </div>
      ))}
      <p className="text-[11px] text-muted">{t("foam.uploadHint")}</p>

      <div className="flex flex-col gap-1 rounded border border-line p-2">
        <div className="flex items-center gap-1 font-medium">
          {t("sim.cavity")}
          {engine?.available ? <Badge tone="ok">{engine.openfoam}</Badge> : <Badge tone="warn">{t("sim.notInstalled")}</Badge>}
        </div>
        <p className="text-[11px] text-muted">{t("sim.cavityHelp")}</p>
        <div className="grid grid-cols-2 gap-1">
          {FIELDS.map(([key, unit]) => (
            <Field key={key} label={`${t(`sim.param.${key}` as MessageKey)} (${unit})`}>
              <TextInput inputMode="decimal" value={texts[key]} onChange={(e) => setField(key, e.target.value)} />
            </Field>
          ))}
        </div>
        {plan ? (
          <p className="num text-[11px] text-muted">
            {t("sim.plan", { re: formatNumber(plan.reynolds, 4), dt: formatNumber(plan.delta_t, 4), steps: plan.steps, writes: plan.writes })}
          </p>
        ) : null}
        {(plan?.notes ?? []).map((n, i) => (
          <Notice key={i} tone="warning">
            {tCode("issue", n.code, n.params)}
          </Notice>
        ))}
        {!engine?.available ? (
          <Notice tone="info">
            {t("sim.engineMissing")}{" "}
            <Button variant="ghost" onClick={() => void simulations.engine(true).then(setEngine)}>
              {t("sim.recheck")}
            </Button>
          </Notice>
        ) : null}
        <Button variant="primary" disabled={!engine?.available || !plan || running?.status === "processing"} onClick={() => void start()}>
          {t("sim.run")}
        </Button>
        {running ? (
          <div className="text-[11px]">
            #{running.id} · {t(`render.status.${running.status}` as MessageKey)}
            {running.error ? <Notice tone="error">{tCode("issue", running.error.code, running.error.params)}</Notice> : null}
          </div>
        ) : null}
      </div>
      {error ? <Notice tone="error">{tError(error)}</Notice> : null}
    </section>
  );
}
