"use client";

import { useState } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Animation, Scene } from "@/lib/api/types";
import { useEditor } from "@/features/editor/state/store";
import { sphereOfBounds } from "@/features/editor/viewport/cameraViews";
import { useViewport } from "@/features/editor/viewport/viewportStore";
import { firstVisible, recolor, retimeSegment, SECONDS_MAX, SECONDS_MIN, segmentsOf, setSpin, spinOf, zoomSegment, type Segment } from "./edits";
import { NAMED_COLORS, parseCommand, type ChatIntent, type ChatKind } from "./parse";

type Message = { id: number; from: "me" | "svs"; text: string; cards?: ChatIntent[]; kinds?: boolean };

const KINDS: ChatKind[] = ["color", "spin", "zoom", "time"];
const DEFAULT_SPIN = 30;
const empty = (kind: ChatKind): ChatIntent => ({ kind, objectId: null, segment: null, color: null, factor: null, seconds: null, degPerSecond: null, stop: false });
let nextId = 1;

/**
 * 말로 편집: 한 줄을 규칙으로 알아듣고(parse.ts), 할 일마다 고르는 칸을 보여 준다.
 * 빠진 물체 · 장면 · 색은 여기서 고르고, [적용]을 눌러야 장면이 바뀐다(한 번의 편집 = Ctrl+Z 한 번).
 */
export function ChatEditPanel() {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const [text, setText] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const objects = scene.objects.filter((o) => o.type !== "light" && o.type !== "group");
  const segments = segmentsOf(scene.animation as Animation);

  const push = (...items: Omit<Message, "id">[]) => setMessages((list) => [...list, ...items.map((m) => ({ ...m, id: nextId++ }))]);

  const send = () => {
    const line = text.trim();
    if (!line) return;
    setText("");
    const parsed = parseCommand(line, { objects: objects.map((o) => ({ id: o.id, name: o.name })), segmentCount: segments.length });
    const replies: Omit<Message, "id">[] = [];
    if (parsed.help) replies.push({ from: "svs", text: t("chat.help") });
    if (parsed.intents.length) replies.push({ from: "svs", text: t("chat.plan"), cards: parsed.intents });
    else if (!parsed.help) replies.push({ from: "svs", text: t("chat.notUnderstood"), kinds: true });
    push({ from: "me", text: line }, ...replies);
  };

  return (
    <div className="flex h-full flex-col gap-2 p-2 text-[12px]">
      <p className="text-[11px] text-muted">{t("chat.about")}</p>
      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto">
        {messages.map((m) => (
          <div key={m.id} className={`flex flex-col gap-1 ${m.from === "me" ? "items-end" : "items-start"}`}>
            <div className={`max-w-[95%] rounded px-2 py-1 ${m.from === "me" ? "bg-accent/15" : "bg-panel-2"}`}>{m.text}</div>
            {m.kinds ? (
              <div className="flex flex-wrap gap-1">
                {KINDS.map((k) => (
                  <Button key={k} onClick={() => push({ from: "svs", text: t("chat.plan"), cards: [empty(k)] })}>{t(`chat.kind.${k}` as MessageKey)}</Button>
                ))}
              </div>
            ) : null}
            {m.cards?.map((card, i) => <Card key={`${m.id}-${i}`} intent={card} />)}
          </div>
        ))}
      </div>
      <form className="flex gap-1" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <input className="min-w-0 flex-1 rounded border border-line bg-bg px-2 py-1" maxLength={300} value={text}
          placeholder={t("chat.placeholder")} onChange={(e) => setText(e.target.value)} aria-label={t("chat.tab")} />
        <Button variant="primary" type="submit" disabled={!text.trim()}>{t("chat.send")}</Button>
      </form>
      <div className="flex flex-wrap gap-1">
        {KINDS.map((k) => (
          <button key={k} type="button" className="rounded border border-line px-1.5 py-0.5 text-[11px] text-muted hover:text-ink"
            onClick={() => push({ from: "svs", text: t("chat.plan"), cards: [empty(k)] })}>
            {t(`chat.kind.${k}` as MessageKey)}
          </button>
        ))}
      </div>
    </div>
  );
}

/** 할 일 하나: 고르는 칸 + [적용] · [취소]. */
function Card({ intent }: { intent: ChatIntent }) {
  const { t } = useI18n();
  const scene = useEditor((s) => s.scene);
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  const selectedId = useEditor((s) => s.selectedId);
  const setTimeline = useEditor((s) => s.setTimeline);
  const bounds = useViewport((s) => s.bounds);
  const anim = scene.animation as Animation;
  const segments = segmentsOf(anim);
  const objects = scene.objects.filter((o) => o.type !== "light" && o.type !== "group");

  const [objectId, setObjectId] = useState<string | null>(intent.objectId ?? (objects.some((o) => o.id === selectedId) ? selectedId : null));
  const [segment, setSegment] = useState<number | null>(intent.segment);
  const [color, setColor] = useState<string | null>(intent.color);
  const target = scene.objects.find((o) => o.id === objectId) ?? null;
  const metal = target?.material.measured_metal ?? null;
  const [dropMeasured, setDropMeasured] = useState(true);
  const startSpin = () => {
    if (intent.stop) return 0;
    if (intent.degPerSecond !== null) return intent.degPerSecond;
    if (intent.seconds) return Math.round(360 / intent.seconds);
    const now = objectId ? spinOf(anim, objectId)?.deg_per_s ?? null : null;
    return Math.round((now ?? DEFAULT_SPIN) * (intent.factor ?? 1));
  };
  const [speed, setSpeed] = useState<number>(startSpin);
  const [axis, setAxis] = useState<0 | 1 | 2>(1);
  const [zoom, setZoom] = useState<number>(intent.factor ?? 1.5);
  const length = (i: number | null) => (i === null || !segments[i] ? null : segments[i].end - segments[i].start);
  const [seconds, setSeconds] = useState<number | null>(() => {
    if (intent.seconds) return intent.seconds;
    const now = length(intent.segment);
    return now === null ? null : Math.round(now * (intent.factor ?? 1) * 10) / 10;
  });
  const [state, setState] = useState<"open" | "applied" | "cancelled">("open");
  if (state === "cancelled") return null;

  const pickObject = (id: string) => {
    setObjectId(id);
    select(id);
    setTimeline({ time: firstVisible(anim, id), preview: true, playing: false });
    if (intent.kind === "spin" && !intent.degPerSecond && !intent.seconds && !intent.stop) {
      setSpeed(Math.round((spinOf(anim, id)?.deg_per_s ?? DEFAULT_SPIN) * (intent.factor ?? 1)));
    }
  };
  const pickSegment = (seg: Segment) => {
    setSegment(seg.index);
    setTimeline({ time: seg.start, preview: true, playing: false });
    if (intent.kind === "time" && !intent.seconds) setSeconds(Math.round((seg.end - seg.start) * (intent.factor ?? 1) * 10) / 10);
  };

  const needsObject = intent.kind === "color" || intent.kind === "spin";
  const needsSegment = intent.kind === "zoom" || intent.kind === "time";
  const ready =
    (!needsObject || objectId !== null) &&
    (!needsSegment || segment !== null) &&
    (intent.kind !== "color" || color !== null) &&
    (intent.kind !== "time" || (seconds !== null && seconds >= SECONDS_MIN && seconds <= SECONDS_MAX));

  const apply = () => {
    if (!ready) return;
    const whole = bounds ? sphereOfBounds(bounds) : { center: [0, 0, 0] as [number, number, number], radius: 10 };
    edit((s: Scene) => {
      const a = s.animation as Animation;
      switch (intent.kind) {
        case "color":
          return recolor(s, objectId!, color!, metal !== null && dropMeasured);
        case "spin": {
          const seg = segment === null ? null : segmentsOf(a)[segment];
          const spin = speed === 0 ? null : { axis, deg_per_s: speed, start: seg ? seg.start : 0, end: seg ? seg.end : null };
          return { ...s, animation: setSpin(a, objectId!, spin) };
        }
        case "zoom":
          return { ...s, animation: zoomSegment(a, s, segment!, zoom, whole) };
        case "time":
          return { ...s, animation: retimeSegment(a, s, segment!, seconds!, whole) };
      }
    });
    setState("applied");
    if (segment !== null && segments[segment]) setTimeline({ time: segments[segment].start, preview: true, playing: true });
  };

  const chip = (on: boolean, label: string, go: () => void, key: string) => (
    <Button key={key} variant={on ? "primary" : "default"} onClick={go} disabled={state === "applied"}>{label}</Button>
  );

  return (
    <div className="flex w-full flex-col gap-1.5 rounded border border-line p-2">
      <div className="font-semibold">{t(`chat.kind.${intent.kind}` as MessageKey)}</div>
      {needsObject ? (
        <>
          <div className="text-[11px] text-muted">{t("chat.pickObject")}</div>
          <div className="flex flex-wrap gap-1">{objects.map((o) => chip(o.id === objectId, o.name || o.id, () => pickObject(o.id), o.id))}</div>
        </>
      ) : null}
      {needsSegment || intent.kind === "spin" ? (
        segments.length ? (
          <>
            <div className="text-[11px] text-muted">{intent.kind === "spin" ? t("chat.range") : t("chat.pickScene")}</div>
            <div className="flex flex-wrap gap-1">
              {intent.kind === "spin" ? chip(segment === null, t("chat.wholeVideo"), () => setSegment(null), "all") : null}
              {segments.map((seg) =>
                chip(segment === seg.index, `${t("chat.scene", { n: seg.index + 1 })}${seg.title ? ` · ${seg.title.slice(0, 24)}` : ""}`, () => pickSegment(seg), `s${seg.index}`),
              )}
            </div>
          </>
        ) : <p className="text-[11px] text-muted">{t("chat.noScenes")}</p>
      ) : null}

      {intent.kind === "color" ? (
        <>
          <div className="text-[11px] text-muted">{t("chat.pickColor")}</div>
          <div className="flex flex-wrap items-center gap-1">
            {NAMED_COLORS.map((c) => (
              <button key={c.hex} type="button" title={c.hex} aria-label={c.hex} disabled={state === "applied"} onClick={() => setColor(c.hex)}
                className={`h-6 w-6 rounded-full border ${color === c.hex ? "border-accent ring-2 ring-accent" : "border-line"}`} style={{ background: c.hex }} />
            ))}
            <input type="color" aria-label={t("chat.pickColor")} value={color ?? target?.material.base_color ?? "#cccccc"} disabled={state === "applied"}
              onChange={(e) => setColor(e.target.value)} className="h-7 w-10 cursor-pointer" />
            <span className="num text-muted">{color ?? "—"}</span>
          </div>
          {metal ? (
            <label className="flex items-start gap-1 text-[11px]">
              <input type="checkbox" checked={dropMeasured} disabled={state === "applied"} onChange={(e) => setDropMeasured(e.target.checked)} />
              <span>{t("chat.measured", { metal })}<br /><span className="text-muted">{t("chat.measuredNote", { metal })}</span></span>
            </label>
          ) : null}
        </>
      ) : null}

      {intent.kind === "spin" ? (
        <>
          <div className="text-[11px] text-muted">{t("chat.axis")}</div>
          <div className="flex flex-wrap gap-1">
            {chip(axis === 1, t("spin.axisModel"), () => setAxis(1), "a1")}
            {chip(axis === 0, t("spin.axisSide"), () => setAxis(0), "a0")}
            {chip(axis === 2, t("spin.axisFront"), () => setAxis(2), "a2")}
          </div>
          <label className="flex flex-col gap-0.5">
            <span>{t("chat.speed", { deg: speed })} · {speed === 0 ? t("chat.stopped") : t("chat.perTurn", { s: Math.round((360 / Math.abs(speed)) * 10) / 10 })}</span>
            <input type="range" min={-360} max={360} step={5} value={speed} disabled={state === "applied"} onChange={(e) => setSpeed(Number(e.target.value))} />
          </label>
        </>
      ) : null}

      {intent.kind === "zoom" ? (
        <label className="flex flex-col gap-0.5">
          <span>{t("chat.closer", { f: zoom.toFixed(2) })}</span>
          <input type="range" min={0.5} max={3} step={0.05} value={zoom} disabled={state === "applied"} onChange={(e) => setZoom(Number(e.target.value))} />
          <span className="text-[11px] text-muted">{t("chat.farther")}</span>
        </label>
      ) : null}

      {intent.kind === "time" ? (
        <label className="flex items-center gap-2">
          <span>{t("chat.seconds")}</span>
          <input type="number" className="num w-20 rounded border border-line bg-bg px-1" min={SECONDS_MIN} max={SECONDS_MAX} step={0.5} value={seconds ?? ""}
            disabled={state === "applied"} onChange={(e) => setSeconds(e.target.value === "" ? null : Number(e.target.value))} />
          {segment !== null && length(segment) !== null ? <span className="text-[11px] text-muted">{t("chat.now", { s: length(segment)!.toFixed(1) })}</span> : null}
        </label>
      ) : null}

      {state === "applied" ? (
        <Notice tone="ok">{t("chat.applied")}</Notice>
      ) : (
        <div className="flex gap-1">
          <Button variant="primary" disabled={!ready} onClick={apply}>{t("chat.apply")}</Button>
          <Button variant="ghost" onClick={() => setState("cancelled")}>{t("chat.cancel")}</Button>
        </div>
      )}
    </div>
  );
}
