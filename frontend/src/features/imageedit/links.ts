/**
 * 요소 사이 관계: 묶음(group, 같이 골라지고 같이 움직임)과 연결(link).
 *
 * 연결은 "from(딸린 요소)의 한 점이 to(대상)의 상자 안 한 자리(fx, fy 비율)에 붙어 있다"는 약속이다.
 * - end "start" · "end": 선 · 화살표의 시작 · 끝점이 붙음.  "all": 요소의 가운데가 붙음(이름표 · 설명 글자).
 * - mode "follow": 대상이 움직이거나 커지면 딸린 요소도 따라감.  "stay": 그 자리에 남고, 어긋나면 끊어짐 경고.
 * 대상이 지워지면 연결은 남겨 두고 "missing" 으로 알린다(사용자가 다시 붙이거나 끊는다).
 */
import { layerBox, shiftLayer, type Box } from "./geometry";
import type { Calibration, Layer, Link, LinkEnd } from "./types";

export type { Link, LinkEnd };
type Pt = { x: number; y: number };
export type LinkStatus = "ok" | "broken" | "missing";
type Ctx = { cal: Calibration | null };

const TOL = 1.5;
const center = (b: Box): Pt => ({ x: b.x + b.w / 2, y: b.y + b.h / 2 });

/** 딸린 요소에서 붙어 있어야 할 점. */
export function dependentPoint(layer: Layer, end: LinkEnd, ctx: Ctx): Pt {
  if ((layer.kind === "line" || layer.kind === "arrow") && end !== "all") return end === "start" ? { x: layer.x1, y: layer.y1 } : { x: layer.x2, y: layer.y2 };
  return center(layerBox(layer, ctx.cal));
}

/** 대상 상자에서 붙을 자리. */
export function anchorPoint(target: Layer, link: Link, ctx: Ctx): Pt {
  const b = layerBox(target, ctx.cal);
  return { x: b.x + b.w * link.fx, y: b.y + b.h * link.fy };
}

export function linkStatus(link: Link, layers: Layer[], ctx: Ctx): LinkStatus {
  const from = layers.find((l) => l.id === link.from);
  const to = layers.find((l) => l.id === link.to);
  if (!from || !to || !to.visible) return "missing";
  const a = anchorPoint(to, link, ctx), p = dependentPoint(from, link.end, ctx);
  return Math.hypot(a.x - p.x, a.y - p.y) <= TOL + (from.kind === "text" ? 2 : 0) ? "ok" : "broken";
}

/** 지금 자리 그대로 연결 만들기(점이 대상 상자 밖이어도 비율로 기억). */
export function makeLink(id: string, from: Layer, to: Layer, end: LinkEnd, ctx: Ctx, mode: Link["mode"] = "follow"): Link {
  const b = layerBox(to, ctx.cal);
  const p = dependentPoint(from, end, ctx);
  return { id, from: from.id, to: to.id, end, fx: b.w ? (p.x - b.x) / b.w : 0.5, fy: b.h ? (p.y - b.y) / b.h : 0.5, mode };
}

/** 딸린 요소를 대상 자리에 다시 붙인 모양. */
export function snapDependent(from: Layer, link: Link, to: Layer, ctx: Ctx): Layer {
  const a = anchorPoint(to, link, ctx);
  if ((from.kind === "line" || from.kind === "arrow") && link.end !== "all") {
    return link.end === "start" ? { ...from, x1: a.x, y1: a.y } : { ...from, x2: a.x, y2: a.y };
  }
  const p = dependentPoint(from, "all", ctx);
  return shiftLayer(from, a.x - p.x, a.y - p.y);
}

/**
 * 바뀐 요소(changed)가 대상인 "따라가기" 연결의 딸린 요소를 따라 옮긴다(딸린 것이 또 대상이면 이어서).
 * 사용자가 직접 옮긴 요소는 손대지 않는다: 그 연결은 어긋나면 끊어짐으로 보인다.
 */
export function followLinks(layers: Layer[], links: Link[], changed: string[], ctx: Ctx): Layer[] {
  if (!links.length || !changed.length) return layers;
  const direct = new Set(changed);
  const moved = new Set(changed);
  let out = layers;
  for (let pass = 0; pass < 6; pass++) {
    let any = false;
    for (const link of links) {
      if (link.mode !== "follow" || !moved.has(link.to) || direct.has(link.from)) continue;
      const from = out.find((l) => l.id === link.from), to = out.find((l) => l.id === link.to);
      if (!from || !to || from.locked) continue;
      const next = snapDependent(from, link, to, ctx);
      if (JSON.stringify(next) === JSON.stringify(from)) continue;
      out = out.map((l) => (l.id === next.id ? next : l));
      if (!moved.has(from.id)) any = true;
      moved.add(from.id);
    }
    if (!any) break;
  }
  return out;
}

/**
 * 글자의 내용 · 크기 · 글꼴만 바뀌면(자리는 그대로) 가운데가 저절로 어긋난다.
 * 잘 붙어 있던 글자는 붙은 자리에 가운데를 다시 맞춘다(이미 끊어져 있던 것은 그대로).
 */
export function keepCentered(before: Layer[], after: Layer[], links: Link[], ctx: Ctx): Layer[] {
  let out = after;
  for (const link of links) {
    if (link.end !== "all") continue;
    const old = before.find((l) => l.id === link.from), now = out.find((l) => l.id === link.from), to = out.find((l) => l.id === link.to);
    if (!old || !now || !to || old === now || old.kind !== "text" || now.kind !== "text" || now.locked) continue;
    if (old.x !== now.x || old.y !== now.y || (old.rotation ?? 0) !== (now.rotation ?? 0)) continue;
    if (linkStatus(link, before, ctx) !== "ok") continue;
    const next = snapDependent(now, link, to, ctx);
    out = out.map((l) => (l.id === next.id ? next : l));
  }
  return out;
}

/** 묶음까지 넓힌 고르기(묶인 요소 하나를 누르면 묶음 전체). */
export function withGroups(ids: string[], layers: Layer[]): string[] {
  const groups = new Set(layers.filter((l) => ids.includes(l.id) && l.group).map((l) => l.group));
  if (!groups.size) return ids;
  return [...new Set([...ids, ...layers.filter((l) => l.group && groups.has(l.group) && !l.locked).map((l) => l.id)])];
}

const isLine = (l: Layer) => l.kind === "line" || l.kind === "arrow";
const area = (b: Box) => b.w * b.h;
const inside = (p: Pt, b: Box, pad: number) => p.x >= b.x - pad && p.x <= b.x + b.w + pad && p.y >= b.y - pad && p.y <= b.y + b.h + pad;

/** 점이 놓인 가장 작은 요소(선 · 화살표 · 숨김 · 잠금 · 그림 절반보다 큰 바탕은 빼고). */
export function targetAt(p: Pt, layers: Layer[], exclude: string, ctx: Ctx, pad: number, canvasArea: number): Layer | null {
  let best: { l: Layer; a: number } | null = null;
  for (const l of layers) {
    if (l.id === exclude || isLine(l) || !l.visible || l.locked) continue;
    const b = layerBox(l, ctx.cal);
    if (area(b) > canvasArea * 0.5 || !inside(p, b, pad)) continue;
    if (!best || area(b) < best.a) best = { l, a: area(b) };
  }
  return best?.l ?? null;
}

/**
 * 연결 자동으로 찾기: 화살표 · 선 끝이 닿은 요소, 도형 안이나 바로 옆의 글자. 이미 있는 연결은 건너뛴다.
 * newId 로 id 를 만든다.
 */
export function findLinks(layers: Layer[], existing: Link[], ctx: Ctx, canvasArea: number, newId: () => string): Link[] {
  const has = (from: string, end: LinkEnd) => existing.some((k) => k.from === from && k.end === end);
  const out: Link[] = [];
  for (const l of layers) {
    if (!l.visible || l.locked) continue;
    if (l.kind === "line" || l.kind === "arrow") {
      for (const end of ["start", "end"] as const) {
        if (has(l.id, end)) continue;
        const t = targetAt(dependentPoint(l, end, ctx), layers, l.id, ctx, Math.max(4, l.width * 2), canvasArea);
        if (t) out.push(makeLink(newId(), l, t, end, ctx));
      }
    } else if (l.kind === "text" && !has(l.id, "all")) {
      const c = dependentPoint(l, "all", ctx);
      const own = layerBox(l, ctx.cal);
      const t = targetAt(c, layers.filter((x) => x.kind !== "text"), l.id, ctx, Math.max(own.h, 6), canvasArea);
      if (t) out.push(makeLink(newId(), l, t, "all", ctx));
    }
  }
  return out;
}

/** 고른 두 요소 연결: 선 · 화살표가 있으면 그 가까운 끝을, 아니면 작은 요소를 큰 요소에. */
export function linkPair(a: Layer, b: Layer, ctx: Ctx, id: string): Link {
  const [from, to] = isLine(a) && !isLine(b) ? [a, b] : isLine(b) && !isLine(a) ? [b, a]
    : area(layerBox(a, ctx.cal)) <= area(layerBox(b, ctx.cal)) ? [a, b] : [b, a];
  if (!isLine(from)) return makeLink(id, from, to, "all", ctx);
  const c = center(layerBox(to, ctx.cal));
  const s = dependentPoint(from, "start", ctx), e = dependentPoint(from, "end", ctx);
  const end = Math.hypot(s.x - c.x, s.y - c.y) <= Math.hypot(e.x - c.x, e.y - c.y) ? "start" : "end";
  return makeLink(id, from, to, end, ctx);
}
