/**
 * 장면: 그림 속 한 칸(단계 · 구조 · 비교). 요소는 layer.scene 으로 장면에 속하고, 장면 사이 화살표와 제목은 어느 장면에도 속하지 않는다.
 * 장면 하나만 열어 고치기 · 순서 바꾸기 · 빼기 · 장면 속 그림만 바꾸기 · 장면 나누기를 여기서 계산한다.
 */
import { layerBox, newId, shiftLayer, unionBox, type Box } from "./geometry";
import { makeLink } from "./links";
import { fitText } from "./textSize";
import type { Calibration, ImageEditSpec, ImageLayer, Layer, Link, Scene, SceneArt, TakenApart } from "./types";

/** 단계 번호 글자의 이름(서버 compose.NUMBER). 순서를 바꿔도 번호는 자리에 남는다. */
export const NUMBER = "Step number";
/** 장면 제목 글자의 이름(서버 compose.TITLE). 길면 두 줄(글자 둘). */
export const TITLE = "Scene title";
type Part = Pick<ImageEditSpec, "layers" | "links" | "scenes">;

export const layersOf = (layers: Layer[], scene: string) => layers.filter((l) => l.scene === scene);

/** 장면이 차지하는 자리: 처음 자리와 요소들을 모두 감싼다. */
export function sceneBox(scene: Scene, layers: Layer[], cal: Calibration | null): Box {
  return unionBox([scene, ...layersOf(layers, scene.id).filter((l) => l.visible).map((l) => layerBox(l, cal))])!;
}

/** 장면 속 글자(위에서 아래로, 단계 번호는 빼고). */
export const textsOf = (layers: Layer[], scene: string) =>
  layersOf(layers, scene).filter((l): l is Extract<Layer, { kind: "text" }> => l.kind === "text" && l.name !== NUMBER).sort((a, b) => a.y - b.y || a.x - b.x);

/** 장면 이름: 그림에 적힌 제목이 있으면 그 글자, 없으면 붙여 둔 이름. */
export const sceneName = (scene: Scene, layers: Layer[]) => textsOf(layers, scene.id).filter((l) => l.name === TITLE).map((l) => l.text).join(" ") || scene.name;

/** 장면 속 그림이 지금 차지하는 상자. */
export const artBox = (layers: Layer[], scene: string, art: SceneArt, cal: Calibration | null): Box | null =>
  unionBox(layers.filter((l) => l.scene === scene && l.group === art.group).map((l) => layerBox({ ...l, opacity: 1 } as Layer, cal)));

/** 처음 연 문서: 그린 그대로인 지금 상자를 적어 둔다(나중에 옮기거나 키운 만큼 새 그림에도 적용하려고). */
export const withBoxes = (part: Part, cal: Calibration | null): Scene[] => part.scenes.map((s) => ({ ...s, arts: s.arts.map((a) => {
  const b = a.box ? null : artBox(part.layers, s.id, a, cal);
  return b ? { ...a, box: [b.x, b.y, b.w, b.h] as SceneArt["box"] } : a;
}) }));
const shiftArt = (a: SceneArt, dx: number, dy: number): SceneArt => ({ ...a, x: a.x + dx, y: a.y + dy, ...(a.box ? { box: [a.box[0] + dx, a.box[1] + dy, a.box[2], a.box[3]] as SceneArt["box"] } : {}) });
/** 그림 전체를 자르거나 여백을 더할 때 장면도 같이. */
export function moveScene(s: Scene, at: (x: number, y: number) => { x: number; y: number }): Scene {
  const a = at(s.x, s.y), b = at(s.x + s.w, s.y + s.h);
  return { ...s, x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y), arts: s.arts.map((r) => { const c = at(r.x, r.y); return shiftArt(r, c.x - r.x, c.y - r.y); }) };
}

/** 화살표가 붙는 윤곽: 이미 붙어 있는 요소, 없으면 첫 그림의 첫 요소. */
function anchorOf(part: Part, scene: Scene): Layer | undefined {
  const mine = layersOf(part.layers, scene.id);
  const ids = new Set(mine.map((l) => l.id));
  const linked = part.links.find((k) => ids.has(k.to) && !ids.has(k.from))?.to;
  return mine.find((l) => l.id === linked) ?? mine.find((l) => l.group === scene.arts[0]?.group);
}

/** 밖에서 온 화살표의 연결을 다른 윤곽으로 옮긴다(화살표는 제자리). */
function relink(links: Link[], layers: Layer[], move: Map<string, Layer>, cal: Calibration | null): Link[] {
  return links.map((k) => {
    const to = move.get(k.to), from = layers.find((l) => l.id === k.from);
    return to && from ? makeLink(k.id, from, to, k.end, { cal }, k.mode) : k;
  });
}

/** 이어진 두 장면의 자리 바꾸기. 번호와 화살표는 자리에 남고 내용만 바뀐다. */
export function swapScenes(part: Part, a: string, b: string, cal: Calibration | null): Part {
  const A = part.scenes.find((s) => s.id === a), B = part.scenes.find((s) => s.id === b);
  if (!A || !B) return part;
  const before = [anchorOf(part, A), anchorOf(part, B)];
  const number = (id: string) => layersOf(part.layers, id).find((l) => l.kind === "text" && l.name === NUMBER) as { text: string } | undefined;
  const texts = [number(a)?.text, number(b)?.text];
  const shift = { [a]: { x: B.x - A.x, y: B.y - A.y }, [b]: { x: A.x - B.x, y: A.y - B.y } };
  const layers = part.layers.map((l) => {
    const d = l.scene ? shift[l.scene] : undefined;
    if (!d) return l;
    const moved = shiftLayer(l, d.x, d.y);
    const text = l.scene === a ? texts[1] : texts[0];
    return moved.kind === "text" && moved.name === NUMBER && text ? { ...moved, text } : moved;
  });
  const placed = (s: Scene): Scene => ({ ...s, x: s.x + shift[s.id].x, y: s.y + shift[s.id].y, arts: s.arts.map((r) => shiftArt(r, shift[s.id].x, shift[s.id].y)) });
  const scenes = part.scenes.map((s) => (s.id === a ? placed(B) : s.id === b ? placed(A) : s));
  const move = new Map<string, Layer>();
  const now = (l: Layer | undefined) => layers.find((x) => x.id === l?.id);
  const [newA, newB] = before.map(now);
  if (before[0] && newB) move.set(before[0].id, newB);
  if (before[1] && newA) move.set(before[1].id, newA);
  return { layers, scenes, links: relink(part.links, layers, move, cal) };
}

/** 앞뒤로 이어진 장면(순서를 바꿀 수 있는 이웃). */
export function neighbour(scenes: Scene[], id: string, by: 1 | -1): Scene | undefined {
  const chain = scenes.filter((s) => s.chain);
  const i = chain.findIndex((s) => s.id === id);
  return i < 0 ? undefined : chain[i + by];
}

/** 장면 빼기. 이어진 단계면 뒤 장면들이 앞으로 와서 빈자리와 번호를 채운다. 붙어 있던 화살표도 같이 지운다. */
export function removeScene(part: Part, id: string, cal: Calibration | null): Part {
  let out = part;
  for (let next = neighbour(out.scenes, id, 1); next; next = neighbour(out.scenes, id, 1)) out = swapScenes(out, id, next.id, cal);
  const mine = new Set(layersOf(out.layers, id).map((l) => l.id));
  const arrows = out.layers.filter((l) => !l.scene && (l.kind === "arrow" || l.kind === "line") && out.links.some((k) => k.from === l.id && mine.has(k.to)));
  const groups = new Set(arrows.flatMap((l) => (l.group ? [l.group] : [])));
  const gone = new Set([...mine, ...arrows.map((l) => l.id), ...out.layers.filter((l) => !l.scene && l.group && groups.has(l.group)).map((l) => l.id)]);
  return { layers: out.layers.filter((l) => !gone.has(l.id)), links: out.links.filter((k) => !gone.has(k.from) && !gone.has(k.to)), scenes: out.scenes.filter((s) => s.id !== id) };
}

/** 장면 속 그림 하나를 새로 그린 요소들로 바꾼다. 쌓인 순서 · 화살표 · 옮겨 둔 자리는 그대로. */
export function replaceArt(part: Part, scene: string, art: SceneArt, drawn: Layer[], anchor: string, cal: Calibration | null): Part {
  const old = part.layers.filter((l) => l.scene === scene && l.group === art.group);
  const ids = new Map(drawn.map((l) => [l.id, newId("p")]));
  const fresh = drawn.map((l): Layer => ({ ...l, id: ids.get(l.id)!, group: art.group, scene, visible: true, locked: false, opacity: l.opacity ?? 1, adjust: old.find((o) => o.adjust)?.adjust ?? null }));
  const outline = fresh.find((l) => l.id === ids.get(anchor));
  const b = artBox(fresh, scene, art, cal);
  const made: SceneArt = { ...art, box: b ? [b.x, b.y, b.w, b.h] : null };
  const gone = new Set(old.map((l) => l.id));
  const at = old.length ? part.layers.findIndex((l) => gone.has(l.id)) : part.layers.length;
  const layers = [...part.layers.slice(0, at), ...fresh, ...part.layers.slice(at).filter((l) => !gone.has(l.id))];
  const links = relink(part.links, layers, new Map(outline ? old.map((l) => [l.id, outline]) : []), cal);
  return { layers, links, scenes: part.scenes.map((s) => (s.id === scene ? { ...s, arts: s.arts.map((a) => (a.group === art.group ? made : a)) } : s)) };
}

/** 지금 그림이 놓인 자리(사용자가 옮기거나 키웠으면 그 자리와 크기). */
export function artPlace(art: SceneArt, now: Box | null): Pick<SceneArt, "x" | "y" | "r"> {
  const start = art.box ? { x: art.box[0], y: art.box[1], w: art.box[2], h: art.box[3] } : null;
  if (!start || !now || !start.w || !start.h) return { x: art.x, y: art.y, r: art.r };
  if ([now.x - start.x, now.y - start.y, now.w - start.w, now.h - start.h].every((d) => Math.abs(d) < 0.01)) return { x: art.x, y: art.y, r: art.r };
  const k = Math.max(now.w / start.w, now.h / start.h);
  return { x: now.x + now.w / 2 + (art.x - start.x - start.w / 2) * k, y: now.y + now.h / 2 + (art.y - start.y - start.h / 2) * k, r: art.r * k };
}

/** 고른 요소들을 장면 하나로. */
export function makeScene(part: Part, ids: string[], name: string, cal: Calibration | null): { part: Part; id: string } | null {
  const chosen = new Set(ids);
  const box = unionBox(part.layers.filter((l) => chosen.has(l.id)).map((l) => layerBox(l, cal)));
  if (!box) return null;
  const id = newId("scene");
  const layers = part.layers.map((l) => (chosen.has(l.id) ? { ...l, scene: id } : l));
  const used = new Set(layers.map((l) => l.scene));
  const scene: Scene = { id, name, kind: "area", x: box.x, y: box.y, w: Math.max(1, box.w), h: Math.max(1, box.h), chain: false, arts: [] };
  return { part: { ...part, layers, scenes: [...part.scenes.filter((s) => used.has(s.id)), scene] }, id };
}

/** 사진 레이어 하나를 칸마다의 조각으로 바꾼다(쌓인 순서 · 자리는 그대로). */
export function cutPhoto(layers: Layer[], photo: ImageLayer, pieces: { src: string; x: number; y: number; w: number; h: number }[]): Layer[] {
  if (pieces.length < 2) return layers;
  return layers.flatMap((l) => (l.id !== photo.id ? [l] : pieces.map((p): Layer => ({ ...photo, id: newId("image"), src: p.src,
    x: photo.x + photo.w * p.x, y: photo.y + photo.h * p.y, w: photo.w * p.w, h: photo.h * p.h }))));
}

/**
 * 한 장으로 붙은 모식도를 물체 · 화살표 · 글자 줄로 바꾼다. 화살표는 양 끝의 물체에 이어 둔다(물체를 옮기면 따라온다).
 * 이미 장면에 든 사진이면 그 장면 안에서만 나누고, 아니면 물체마다 장면을 만든다.
 */
export function takeApart(part: Part, photo: ImageLayer, got: TakenApart, name: (n: number) => string, cal: Calibration | null): Part {
  if (got.pieces.length < 2) return part;
  const fresh = !photo.scene && got.scenes > 1;
  const ids = fresh ? Array.from({ length: got.scenes }, () => newId("scene")) : [];
  const home = (n: number | null) => (fresh ? (n === null ? null : ids[n]) : photo.scene ?? null);
  const objects = new Map<number, Layer>();
  const made: Layer[] = got.pieces.map((p) => {
    const layer: ImageLayer = { ...photo, id: newId("image"), name: "", src: p.src, scene: home(p.scene), x: photo.x + photo.w * p.x, y: photo.y + photo.h * p.y, w: photo.w * p.w, h: photo.h * p.h,
      look: p.kind === "text" ? { size: Math.max(1, photo.h * p.tall), bold: p.bold, color: p.color, caption: p.caption } : null };
    if (p.kind === "object" && p.scene !== null) objects.set(p.scene, layer);
    return layer;
  });
  const links: Link[] = [];
  for (const a of got.arrows) {
    const arrow: Layer = { id: newId("arrow"), name: "", visible: true, locked: false, opacity: photo.opacity, group: null, scene: home(a.scene), adjust: photo.adjust ?? null, kind: a.head ? "arrow" : "line",
      x1: photo.x + photo.w * a.x1, y1: photo.y + photo.h * a.y1, x2: photo.x + photo.w * a.x2, y2: photo.y + photo.h * a.y2, color: a.color, width: Math.max(0.5, photo.h * a.width), head: photo.h * a.head, dash: false, both: a.both };
    made.push(arrow);
    const from = a.start === null ? undefined : objects.get(a.start), to = a.scene === null ? undefined : objects.get(a.scene);
    if (from) links.push(makeLink(newId("link"), arrow, from, "start", { cal }));
    if (to) links.push(makeLink(newId("link"), arrow, to, "end", { cal }));
  }
  const at = part.layers.findIndex((l) => l.id === photo.id);
  const layers = [...part.layers.slice(0, at), ...made, ...part.layers.slice(at + 1)];
  const scenes = ids.map((id, i): Scene => {
    const b = unionBox(made.filter((l) => l.scene === id).map((l) => layerBox(l, cal)))!;
    return { id, name: name(part.scenes.length + i + 1), kind: "area", x: b.x, y: b.y, w: Math.max(1, b.w), h: Math.max(1, b.h), chain: false, arts: [] };
  });
  return { layers, links: [...part.links.filter((k) => k.from !== photo.id && k.to !== photo.id), ...links], scenes: [...part.scenes, ...scenes] };
}

/** 사진에서 떼어 낸 글자 줄을 사용자가 친 글자로 바꾼다. 자리 · 크기 · 굵기 · 색은 사진 그대로. */
export function typeLine(layers: Layer[], line: ImageLayer, text: string): Layer[] {
  const { look } = line;
  if (!look || !text.trim()) return layers;
  const { id, visible, locked, opacity, group, scene, adjust } = line;
  const typed: Layer = { id, name: look.caption ? TITLE : "", visible, locked, opacity, group, scene, adjust, kind: "text", text: text.trim(), ...fitText(line, look.size, text.trim(), look.bold),
    color: look.color, bold: look.bold, italic: false, font: "arial", background: null, rotation: 0 };
  return layers.map((l) => (l.id === line.id ? typed : l));
}

/**
 * 빈 곳을 기준으로 장면 나누기(논문에서 가져온 여러 칸 그림). 가까운 요소끼리 묶고, 작은 조각은 가장 가까운 장면에 붙인다.
 * 나눌 수 없으면(한 덩어리) 빈 목록.
 */
export function splitScenes(layers: Layer[], W: number, H: number, cal: Calibration | null): string[][] {
  const items = layers.filter((l) => l.visible).map((l) => ({ id: l.id, b: layerBox(l, cal) }))
    .filter(({ b }) => b.w * b.h < W * H * 0.5 && b.x < W && b.y < H && b.x + b.w > 0 && b.y + b.h > 0);
  const gapBetween = (a: Box, b: Box) => Math.max(a.x - (b.x + b.w), b.x - (a.x + a.w), a.y - (b.y + b.h), b.y - (a.y + a.h), 0);
  const cluster = (gap: number) => {
    let groups = items.map(({ id, b }) => ({ ids: [id], b }));
    for (let changed = true; changed;) {
      changed = false;
      const out: typeof groups = [];
      for (const g of groups) {
        const near = out.find((o) => gapBetween(o.b, g.b) <= gap);
        if (near) {
          near.ids = [...near.ids, ...g.ids];
          near.b = unionBox([near.b, g.b])!;
          changed = true;
        } else out.push({ ...g });
      }
      groups = out;
    }
    return groups;
  };
  for (const part of [0.008, 0.014, 0.022, 0.035]) {
    const all = cluster(Math.max(W, H) * part);
    const big = all.filter((g) => g.b.w * g.b.h >= W * H * 0.015);
    if (big.length < 2) return [];
    if (big.length > 16) continue;
    for (const small of all.filter((g) => !big.includes(g))) {
      const home = [...big].sort((a, b) => gapBetween(a.b, small.b) - gapBetween(b.b, small.b))[0];
      home.ids.push(...small.ids);
    }
    const row = (g: { b: Box }) => g.b.y + g.b.h / 2;
    // 줄(세로로 겹치는 것끼리) → 왼쪽부터
    return big.sort((a, b) => (Math.abs(row(a) - row(b)) < Math.min(a.b.h, b.b.h) / 2 ? a.b.x - b.b.x : row(a) - row(b))).map((g) => g.ids);
  }
  return [];
}
