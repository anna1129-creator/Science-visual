"use client";

import { useEffect, useRef, useState } from "react";
import { Button, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { layerImages, paperFigures } from "@/lib/api/endpoints";
import { LayerShape } from "../LayerShape";
import { artBox, artPlace, cutPhoto, layersOf, makeScene, neighbour, removeScene, replaceArt, sceneBox, sceneName, splitScenes, swapScenes, textsOf, TITLE } from "../scenes";
import { textSize } from "../textSize";
import type { Calibration, ImageEditSpec, ImageLayer, Layer, Scene, SceneArt, SceneChoices, TextLayer } from "../types";
import { Section } from "./common";

type Part = Pick<ImageEditSpec, "layers" | "links" | "scenes">;
interface Props {
  projectId: number;
  spec: ImageEditSpec;
  size: { width: number; height: number };
  focus: string | null;
  selectedIds: string[];
  onFocus: (id: string | null) => void;
  onPart: (part: Part) => void;
  /** 글자를 치는 동안 · 다 쳤을 때. */
  onLive: (layer: Layer) => void;
  onSettle: () => void;
  onExport: (scene: string, format: "png" | "svg" | "pdf") => void;
  exporting: boolean;
}

function Thumb({ scene, layers, calibration }: { scene: Scene; layers: Layer[]; calibration: Calibration | null }) {
  const b = sceneBox(scene, layers, calibration);
  return (
    <svg viewBox={`${b.x} ${b.y} ${b.w} ${b.h}`} className="h-24 w-full bg-white" preserveAspectRatio="xMidYMid meet" aria-hidden>
      {layersOf(layers, scene.id).map((l) => <LayerShape key={l.id} layer={l} calibration={calibration} />)}
    </svg>
  );
}

/** 장면 칸: 전체에서는 장면 목록, 하나를 열면 그 장면의 글자 · 그림 · 순서를 고친다. */
export function ScenesPanel(props: Props) {
  const { projectId, spec, size, focus, selectedIds, onFocus, onPart } = props;
  const { t, tError } = useI18n();
  const [none, setNone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const scene = spec.scenes.find((s) => s.id === focus);
  if (scene) return <OneScene key={scene.id} {...props} scene={scene} />;
  const name = () => t("sc.defaultName", { n: spec.scenes.length + 1 });
  const split = async () => {
    setBusy(true);
    setError(null);
    let part: Part = spec;
    try {
      // 여러 칸이 사진 한 장에 들어 있으면 먼저 칸마다 자른다
      const photos = spec.layers.filter((l): l is ImageLayer => l.kind === "image" && l.role === "photo" && !l.scene && !l.rotation && !l.flip_h && !l.flip_v && l.w * l.h > size.width * size.height * 0.08);
      for (const photo of photos) part = { ...part, layers: cutPhoto(part.layers, photo, await layerImages.split(projectId, photo.src)) };
    } catch (e) {
      setError(e);
      return setBusy(false);
    }
    setBusy(false);
    const whole = part;
    const free = part.layers.filter((l) => !l.scene);
    for (const ids of splitScenes(free, size.width, size.height, spec.calibration)) {
      part = makeScene(part, ids, t("sc.defaultName", { n: part.scenes.length + 1 }), spec.calibration)?.part ?? part;
    }
    setNone(part === whole);
    if (part !== whole) onPart(part);
  };
  return (
    <div className="flex flex-col gap-2 p-3">
      <p className="text-[11px] text-muted">{spec.scenes.length ? t("sc.help") : t("sc.none")}</p>
      <div className="grid grid-cols-2 gap-2">
        {spec.scenes.map((s, i) => (
          <button key={s.id} type="button" onClick={() => onFocus(s.id)} title={t("sc.open", { name: sceneName(s, spec.layers) })}
            className="flex flex-col overflow-hidden rounded border border-line text-left hover:border-accent focus-visible:border-accent">
            <Thumb scene={s} layers={spec.layers} calibration={spec.calibration} />
            <span className="line-clamp-2 border-t border-line px-1.5 py-1 text-[11px] leading-tight"><b className="num mr-1">{i + 1}</b>{sceneName(s, spec.layers)}</span>
          </button>
        ))}
      </div>
      {error ? <p role="alert" className="text-[11px] text-err">{tError(error)}</p> : null}
      {none ? <p className="text-[11px] text-warn">{t("sc.cannotSplit")}</p> : null}
      <div className="flex flex-wrap gap-1.5">
        {spec.scenes.length ? null : <Button variant="primary" disabled={busy || !spec.layers.length} onClick={() => void split()}>{t(busy ? "sc.splitting" : "sc.split")}</Button>}
        <Button disabled={!selectedIds.length} title={t("sc.fromSelectionHelp")} onClick={() => {
          const made = makeScene(spec, selectedIds, name(), spec.calibration);
          if (made) onPart(made.part);
        }}>{t("sc.fromSelection")}</Button>
      </div>
    </div>
  );
}

function OneScene({ spec, scene, onFocus, onPart, onLive, onSettle, onExport, exporting }: Props & { scene: Scene }) {
  const { t } = useI18n();
  const i = spec.scenes.indexOf(scene);
  const cal = spec.calibration;
  const before = neighbour(spec.scenes, scene.id, -1), after = neighbour(spec.scenes, scene.id, 1);
  const rename = (name: string) => onPart({ ...spec, scenes: spec.scenes.map((s) => (s.id === scene.id ? { ...s, name } : s)) });
  return (
    <div className="flex flex-col">
      <div className="flex items-center gap-1 border-b border-line px-3 py-2">
        <Button variant="primary" onClick={() => onFocus(null)}>← {t("sc.all")}</Button>
        <span className="num ml-auto text-[11px] text-muted">{i + 1} / {spec.scenes.length}</span>
        <Button disabled={i <= 0} aria-label={t("sc.prev")} title={t("sc.prev")} onClick={() => onFocus(spec.scenes[i - 1].id)}>‹</Button>
        <Button disabled={i >= spec.scenes.length - 1} aria-label={t("sc.next")} title={t("sc.next")} onClick={() => onFocus(spec.scenes[i + 1].id)}>›</Button>
      </div>
      {textsOf(spec.layers, scene.id).some((l) => l.name === TITLE) ? null : <Section title={t("sc.name")}>
        <TextInput key={scene.name} defaultValue={scene.name} maxLength={120} aria-label={t("sc.name")} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
          onBlur={(e) => { if (e.target.value.trim() && e.target.value !== scene.name) rename(e.target.value.trim()); }} />
      </Section>}
      <Section title={t("sc.texts")}>
        {textsOf(spec.layers, scene.id).map((l) => (
          <SceneText key={l.id} layer={l} arts={scene.arts} onLive={onLive} onSettle={onSettle}
            onRemove={() => onPart({ ...spec, layers: spec.layers.filter((x) => x.id !== l.id), links: spec.links.filter((k) => k.from !== l.id && k.to !== l.id) })} />
        ))}
        <p className="text-[11px] text-muted">{t("sc.textsHelp")}</p>
      </Section>
      {spec.paper ? scene.arts.map((art) => <ArtForm key={art.group} spec={spec} scene={scene} art={art} cal={cal} onPart={onPart} />) : null}
      <Section title={t("sc.arrange")}>
        <div className="flex flex-wrap gap-1.5">
          {scene.chain ? (
            <>
              <Button disabled={!before} onClick={() => before && onPart(swapScenes(spec, scene.id, before.id, cal))}>← {t("sc.earlier")}</Button>
              <Button disabled={!after} onClick={() => after && onPart(swapScenes(spec, scene.id, after.id, cal))}>{t("sc.later")} →</Button>
            </>
          ) : null}
          <Button variant="danger" onClick={() => { onPart(removeScene(spec, scene.id, cal)); onFocus(null); }}>{t("sc.remove")}</Button>
        </div>
        <p className="text-[11px] text-muted">{t(scene.chain ? "sc.arrangeHelp" : "sc.removeHelp")}</p>
      </Section>
      <Section title={t("sc.export")}>
        <div className="flex gap-1.5">
          {(["png", "svg", "pdf"] as const).map((f) => <Button key={f} disabled={exporting} onClick={() => onExport(scene.id, f)}>{f.toUpperCase()}</Button>)}
        </div>
      </Section>
    </div>
  );
}

/** 글자 한 줄. 그림 아래 가운데에 놓인 글자는 길이가 바뀌어도 가운데를 지킨다. 다 지우면 그 글자를 없앤다. */
function SceneText({ layer, arts, onLive, onSettle, onRemove }: { layer: TextLayer; arts: SceneArt[]; onLive: (l: Layer) => void; onSettle: () => void; onRemove: () => void }) {
  const { t } = useI18n();
  const [empty, setEmpty] = useState(false);
  const change = (text: string) => {
    setEmpty(!text.trim());
    if (!text.trim()) return;
    const was = textSize(layer).w, middle = layer.x + was / 2;
    const centered = !layer.rotation && arts.some((a) => Math.abs(a.x - middle) < Math.max(4, layer.size * 0.3));
    onLive({ ...layer, text, x: centered ? middle - textSize({ ...layer, text }).w / 2 : layer.x });
  };
  return <TextInput value={empty ? "" : layer.text} maxLength={500} aria-label={t("sc.texts")} onChange={(e) => change(e.target.value)}
    onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} onBlur={() => (empty ? onRemove() : onSettle())} />;
}

const VIEW = { parts: [28, 22], subject: [20, 16], crystal: [28, 24] } as const;
/** 고를 수 있는 것은 논문마다 한 번만 묻는다. */
const asked = new Map<string, Promise<SceneChoices>>();

/** 장면 속 그림: 모양 · 금속 · 부품 · 값 · 보는 방향을 바꾸면 이 그림만 다시 그린다. */
function ArtForm({ spec, scene, art, cal, onPart }: { spec: ImageEditSpec; scene: Scene; art: SceneArt; cal: Calibration | null; onPart: (p: Part) => void }) {
  const { t, tError } = useI18n();
  const paper = spec.paper!;
  const [choices, setChoices] = useState<SceneChoices | null>(null);
  const [draft, setDraft] = useState<SceneArt | null>(null); // 그리는 동안 화면에 보일 값
  const [error, setError] = useState<unknown>(null);
  const latest = useRef({ spec, n: 0 });
  latest.current.spec = spec;
  const key = `${paper.sha256}/${paper.read_id}`;
  useEffect(() => {
    let live = true;
    if (!asked.has(key)) asked.set(key, paperFigures.choices(paper));
    asked.get(key)!.then((c) => live && setChoices(c), (e) => { asked.delete(key); if (live) setError(e); });
    return () => { live = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = async (patch: Partial<SceneArt>) => {
    const n = ++latest.current.n;
    const wanted = { ...(draft ?? art), ...patch };
    setDraft(wanted);
    setError(null);
    try {
      // 사용자가 그림을 옮기거나 키웠으면 새 그림도 그 자리 · 그 크기로
      const next = { ...wanted, ...artPlace(art, artBox(latest.current.spec.layers, scene.id, art, cal)) };
      const drawn = await paperFigures.drawArt(paper, next);
      if (n !== latest.current.n) return; // 그사이 또 바꿨다
      onPart(replaceArt(latest.current.spec, scene.id, next, drawn.layers, drawn.anchor, cal));
      setDraft(null);
    } catch (e) {
      if (n !== latest.current.n) return;
      setError(e);
      setDraft(null);
    }
  };

  const v = draft ?? art;
  if (!choices) return <Section title={art.name || t("sc.picture")}>{error ? <p className="text-[11px] text-err">{tError(error)}</p> : <p className="text-[11px] text-muted">{t("common.loading")}</p>}</Section>;
  const built = choices.built_from_parts;
  const whole = built ? v.parts.length > 0 : v.shape === "subject";
  const kind = built ? "parts" : v.shape === "subject" ? "subject" : "crystal";
  const turns = built ? whole : v.shape !== null && !["sphere", "cluster", "rod"].includes(v.shape);
  const [yaw, pitch] = [v.yaw ?? VIEW[kind][0], v.pitch ?? VIEW[kind][1]];
  const word = (group: string, name: string) => t(`sc.${group}.${name}` as MessageKey);
  const picked = v.vessel && !(built && v.parts.length) && (v.vessel === "tube" || !v.shape) ? `vessel:${v.vessel}` : v.shape ? `shape:${v.shape}` : "vessel:beaker";
  return (
    <Section title={scene.arts.length > 1 ? `${t("sc.picture")} · ${art.name}` : t("sc.picture")} right={draft ? <span className="text-[11px] text-accent">{t("sc.drawing")}</span> : null}>
      {error ? <p role="alert" className="text-[11px] text-err">{tError(error)}</p> : null}
      {built ? (
        <fieldset className="flex flex-col gap-1">
          <legend className="text-[11px] text-muted">{t("sc.parts")}</legend>
          {choices.parts.map((p) => (
            <label key={p.id} className="flex items-center gap-1.5 text-[12px]">
              <input type="checkbox" checked={v.parts.includes(p.id)} disabled={v.parts.length === 1 && v.parts[0] === p.id && !v.vessel}
                onChange={(e) => void set({ parts: choices.parts.map((x) => x.id).filter((id) => (id === p.id ? e.target.checked : v.parts.includes(id))) })} />
              {p.label}
            </label>
          ))}
        </fieldset>
      ) : (
        <Row label={t("sc.shape")}>
          <Select value={picked} aria-label={t("sc.shape")} onChange={(e) => {
            const [group, name] = e.target.value.split(":");
            void set(group === "shape" ? { shape: name, vessel: "", metal: v.metal ?? "Au" } : name === "tube" ? { vessel: "tube" } : { vessel: "", shape: null, shell: false });
          }}>
            {choices.shapes.map((s) => <option key={s} value={`shape:${s}`}>{word("shapes", s)}</option>)}
            {choices.vessels.map((s) => <option key={s} value={`vessel:${s}`}>{word("vessels", s)}</option>)}
          </Select>
        </Row>
      )}
      {choices.has_metal && (whole || (!built && v.shape)) ? (
        <Row label={t("sc.metal")}>
          <Select value={v.metal ?? ""} aria-label={t("sc.metal")} onChange={(e) => void set({ metal: e.target.value || null })}>
            {built ? <option value="">{t("sc.metalAsIs")}</option> : null}
            {choices.metals.map((m) => <option key={m} value={m}>{word("metals", m)}</option>)}
          </Select>
        </Row>
      ) : null}
      {!built && v.shape && !v.vessel ? (
        <div className="flex flex-wrap gap-x-3 gap-y-1">
          {(["shell", ...(v.shell ? ["porous", "cavity"] as const : []), ...(v.shell && v.cavity ? ["seed"] as const : [])] as const).map((k) => (
            <label key={k} className="flex items-center gap-1.5 text-[12px]"><input type="checkbox" checked={v[k]} onChange={(e) => void set({ [k]: e.target.checked })} />{t(`sc.${k}`)}</label>
          ))}
        </div>
      ) : null}
      {whole && choices.has_hand ? (
        <Row label={t("sc.hand")}>
          <Select value={v.hand} aria-label={t("sc.hand")} onChange={(e) => void set({ hand: e.target.value as "left" | "right" })}>
            <option value="left">{t("sc.left")}</option><option value="right">{t("sc.right")}</option>
          </Select>
        </Row>
      ) : null}
      {whole ? choices.values.map((x) => (
        <Row key={x.name} label={x.label}>
          <NumberBox value={v.values[x.name] ?? x.value} unit={x.unit === "deg" ? "°" : x.unit} label={x.label} onDone={(value) => void set({ values: { ...v.values, [x.name]: value } })} />
        </Row>
      )) : null}
      {turns ? (
        <>
          <Angle label={t("sc.yaw")} value={yaw} limit={180} onDone={(value) => void set({ yaw: value, pitch })} />
          <Angle label={t("sc.pitch")} value={pitch} limit={90} onDone={(value) => void set({ pitch: value, yaw })} />
        </>
      ) : null}
      <p className="text-[11px] text-muted">{t("sc.pictureHelp")}</p>
    </Section>
  );
}

const Row = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="flex items-center gap-2 text-[12px]"><span className="w-28 shrink-0 truncate text-[11px] text-muted" title={label}>{label}</span><div className="min-w-0 flex-1">{children}</div></div>
);

function NumberBox({ value, unit, label, onDone }: { value: number; unit: string; label: string; onDone: (v: number) => void }) {
  const [text, setText] = useState<string | null>(null);
  const done = () => {
    const next = Number(text);
    if (text !== null && text.trim() && Number.isFinite(next) && next !== value) onDone(next);
    setText(null);
  };
  return (
    <span className="flex items-center gap-1">
      <TextInput type="number" step="any" aria-label={label} value={text ?? String(value)} onChange={(e) => setText(e.target.value)} onBlur={done} onKeyDown={(e) => { if (e.key === "Enter") done(); }} />
      <span className="w-7 text-[11px] text-muted">{unit}</span>
    </span>
  );
}

function Angle({ label, value, limit, onDone }: { label: string; value: number; limit: number; onDone: (v: number) => void }) {
  const [now, setNow] = useState<number | null>(null);
  const done = () => {
    if (now !== null && now !== value) onDone(now);
    setNow(null);
  };
  return (
    <Row label={label}>
      <span className="flex items-center gap-2">
        <input type="range" className="min-w-0 flex-1" aria-label={label} min={-limit} max={limit} step={2} value={now ?? value} onChange={(e) => setNow(Number(e.target.value))} onPointerUp={done} onKeyUp={done} onBlur={done} />
        <span className="num w-10 text-right text-[11px]">{now ?? value}°</span>
      </span>
    </Row>
  );
}
