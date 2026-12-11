/** 패스 레이어의 d(절대 좌표 M · L · C · Z, 서버 app/imageedit/pathdata.py 와 같은 규칙): 읽기 · 쓰기 · 옮기기 · 점 고치기 · 도형 만들기. */
import type { Box } from "./geometry";

type Pt = { x: number; y: number };
export type Seg = { c: "M" | "L" | "C" | "Z"; p: number[] };

const TOKEN = /[MLCZ]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g;
const COUNT = { M: 2, L: 2, C: 6, Z: 0 } as const;
const cache = new Map<string, Seg[]>();

/** d → 조각들. 틀린 모양이면 빈 목록. 같은 d 는 다시 읽지 않는다(그림 하나에 패스가 수천 개). */
export function parsePath(d: string): Seg[] {
  const hit = cache.get(d);
  if (hit) return hit;
  const out: Seg[] = [];
  let cmd: Seg["c"] | null = null;
  let nums: number[] = [];
  const flush = () => {
    if (!cmd) return;
    const need = COUNT[cmd];
    if (need === 0) return void out.push({ c: "Z", p: [] });
    for (let i = 0; i + need <= nums.length; i += need) out.push({ c: cmd === "M" && i > 0 ? "L" : cmd, p: nums.slice(i, i + need) });
  };
  for (const token of d.match(TOKEN) ?? []) {
    if (token in COUNT) {
      flush();
      cmd = token as Seg["c"];
      nums = [];
    } else nums.push(Number(token));
  }
  flush();
  const segs = out.length && out[0].c === "M" ? out : [];
  if (cache.size > 6000) cache.clear();
  cache.set(d, segs);
  return segs;
}

const n = (v: number) => {
  const s = (Math.round(v * 100) / 100).toString();
  return s === "-0" ? "0" : s;
};

export function formatPath(segs: Seg[]): string {
  return segs.map((s) => (s.c === "Z" ? "Z" : s.c + s.p.map(n).join(" "))).join(" ");
}

/** 모든 점(끝점 · 조절점)을 f 로 옮긴 새 d. */
export function mapPath(d: string, f: (x: number, y: number) => Pt): string {
  return formatPath(parsePath(d).map((s) => {
    const p: number[] = [];
    for (let i = 0; i < s.p.length; i += 2) {
      const q = f(s.p[i], s.p[i + 1]);
      p.push(q.x, q.y);
    }
    return { c: s.c, p };
  }));
}

/** 조절점까지 넣은 상자(곡선은 조절점 안에 들어 있어 조금 넉넉하다). */
export function pathBox(d: string): Box {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const s of parsePath(d)) {
    for (let i = 0; i < s.p.length; i += 2) {
      x0 = Math.min(x0, s.p[i]); x1 = Math.max(x1, s.p[i]);
      y0 = Math.min(y0, s.p[i + 1]); y1 = Math.max(y1, s.p[i + 1]);
    }
  }
  return Number.isFinite(x0) ? { x: x0, y: y0, w: x1 - x0, h: y1 - y0 } : { x: 0, y: 0, w: 0, h: 0 };
}

const end = (s: Seg): Pt => ({ x: s.p[s.p.length - 2], y: s.p[s.p.length - 1] });

function bezier(a: Pt, c1: Pt, c2: Pt, b: Pt, t: number): Pt {
  const u = 1 - t;
  return {
    x: u * u * u * a.x + 3 * u * u * t * c1.x + 3 * u * t * t * c2.x + t * t * t * b.x,
    y: u * u * u * a.y + 3 * u * u * t * c1.y + 3 * u * t * t * c2.y + t * t * t * b.y,
  };
}

/** 꺾은선으로 펴기(누르기 판정용). 하위 패스마다 점 목록과 닫힘 여부. */
export function flatten(segs: Seg[], steps = 8): { pts: Pt[]; closed: boolean }[] {
  const out: { pts: Pt[]; closed: boolean }[] = [];
  let cur: { pts: Pt[]; closed: boolean } | null = null;
  for (const s of segs) {
    if (s.c === "M") {
      cur = { pts: [end(s)], closed: false };
      out.push(cur);
    } else if (!cur) continue;
    else if (s.c === "L") cur.pts.push(end(s));
    else if (s.c === "C") {
      const a = cur.pts[cur.pts.length - 1];
      const c1 = { x: s.p[0], y: s.p[1] }, c2 = { x: s.p[2], y: s.p[3] }, b = end(s);
      for (let i = 1; i <= steps; i++) cur.pts.push(bezier(a, c1, c2, b, i / steps));
    } else {
      cur.closed = true;
      const start: Pt = cur.pts[0];
      cur = { pts: [start], closed: false };
      out.push(cur);
    }
  }
  return out.filter((sp) => sp.pts.length > 1);
}

function distToSegment(p: Pt, a: Pt, b: Pt): { d: number; t: number } {
  const dx = b.x - a.x, dy = b.y - a.y;
  const len2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2));
  return { d: Math.hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy)), t };
}

/** 칠한 패스면 안쪽(짝홀 규칙), 아니면 선 가까이(tolerance 안)를 누른 것. */
export function hitPath(d: string, filled: boolean, p: Pt, tolerance: number): boolean {
  const parts = flatten(parsePath(d));
  let inside = false;
  for (const { pts, closed } of parts) {
    for (let i = 1; i < pts.length; i++) if (distToSegment(p, pts[i - 1], pts[i]).d <= tolerance) return true;
    if (closed && distToSegment(p, pts[pts.length - 1], pts[0]).d <= tolerance) return true;
    if (!filled) continue;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const a = pts[i], b = pts[j];
      if (a.y > p.y !== b.y > p.y && p.x < ((b.x - a.x) * (p.y - a.y)) / (b.y - a.y) + a.x) inside = !inside;
    }
  }
  return inside;
}

/* ---------- 점 고치기 ---------- */

/** 끝점(앵커)이 있는 조각 번호들(Z 빼고). */
export const anchors = (segs: Seg[]) => segs.flatMap((s, i) => (s.c === "Z" ? [] : [i]));

export type NodePart = "anchor" | "c1" | "c2";

/** 점 하나를 to 로. 끝점을 옮기면 붙은 조절점(이 조각의 c2, 다음 조각의 c1)도 같이 옮긴다. */
export function moveNode(segs: Seg[], i: number, part: NodePart, to: Pt): Seg[] {
  const out = segs.map((s) => ({ c: s.c, p: [...s.p] }));
  const s = out[i];
  if (!s || s.c === "Z") return segs;
  if (part === "c1" && s.c === "C") [s.p[0], s.p[1]] = [to.x, to.y];
  else if (part === "c2" && s.c === "C") [s.p[2], s.p[3]] = [to.x, to.y];
  else if (part === "anchor") {
    const k = s.p.length - 2;
    const dx = to.x - s.p[k], dy = to.y - s.p[k + 1];
    s.p[k] = to.x;
    s.p[k + 1] = to.y;
    if (s.c === "C") { s.p[2] += dx; s.p[3] += dy; }
    const next = out[i + 1];
    if (next?.c === "C") { next.p[0] += dx; next.p[1] += dy; }
  }
  return out;
}

/** 점 지우기. 하위 패스의 첫 점(M)을 지우면 다음 점이 첫 점이 된다. 점이 2개 아래로 줄면 그대로. */
export function deleteNode(segs: Seg[], i: number): Seg[] {
  if (anchors(segs).length <= 2 || !segs[i] || segs[i].c === "Z") return segs;
  const out = segs.map((s) => ({ c: s.c, p: [...s.p] }));
  const next = out[i + 1];
  if (out[i].c === "M") {
    // 혼자 남은 첫 점(뒤가 Z · M · 끝)은 그 Z 까지 지운다
    if (!next || next.c === "Z" || next.c === "M") return out.filter((_, k) => k !== i && !(k === i + 1 && next?.c === "Z"));
    out[i + 1] = { c: "M", p: next.p.slice(-2) };
  }
  out.splice(i, 1);
  return out;
}

/** 조각 i 의 t 자리에 점 넣기(곡선은 모양 그대로 둘로 나눔). */
export function splitSegment(segs: Seg[], i: number, t: number): Seg[] {
  const s = segs[i];
  if (!s || (s.c !== "L" && s.c !== "C") || i === 0) return segs;
  const a = end(segs[i - 1].c === "Z" ? segs[0] : segs[i - 1]);
  const out = [...segs];
  if (s.c === "L") {
    const b = end(s);
    out.splice(i, 1, { c: "L", p: [a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t] }, s);
    return out;
  }
  const [c1x, c1y, c2x, c2y, bx, by] = s.p;
  const lerp = (p: Pt, q: Pt): Pt => ({ x: p.x + (q.x - p.x) * t, y: p.y + (q.y - p.y) * t });
  const c1 = { x: c1x, y: c1y }, c2 = { x: c2x, y: c2y }, b = { x: bx, y: by };
  const ab = lerp(a, c1), bc = lerp(c1, c2), cd = lerp(c2, b), abc = lerp(ab, bc), bcd = lerp(bc, cd), m = lerp(abc, bcd);
  out.splice(i, 1, { c: "C", p: [ab.x, ab.y, abc.x, abc.y, m.x, m.y] }, { c: "C", p: [bcd.x, bcd.y, cd.x, cd.y, b.x, b.y] });
  return out;
}

/** p 에 가장 가까운 조각과 그 안의 자리 t. */
export function nearestSegment(segs: Seg[], p: Pt): { i: number; t: number; d: number } | null {
  let best: { i: number; t: number; d: number } | null = null;
  let prev: Pt | null = null;
  let start: Pt | null = null;
  for (let i = 0; i < segs.length; i++) {
    const s = segs[i];
    if (s.c === "M") {
      prev = start = end(s);
      continue;
    }
    if (s.c === "Z") {
      prev = start;
      continue;
    }
    if (!prev) continue;
    const a = prev;
    const steps = s.c === "C" ? 16 : 1;
    let last = a;
    for (let k = 1; k <= steps; k++) {
      const q = s.c === "C" ? bezier(a, { x: s.p[0], y: s.p[1] }, { x: s.p[2], y: s.p[3] }, end(s), k / steps) : end(s);
      const r = distToSegment(p, last, q);
      if (!best || r.d < best.d) best = { i, t: (k - 1 + r.t) / steps, d: r.d };
      last = q;
    }
    prev = end(s);
  }
  return best;
}

/** 모난 점 ↔ 부드러운 점: 이 점으로 들어오고 나가는 조각을 곡선(조절점 1/3 자리) 또는 직선으로. */
export function toggleSmooth(segs: Seg[], i: number): Seg[] {
  const s = segs[i];
  if (!s || s.c === "Z") return segs;
  const out = segs.map((x) => ({ c: x.c, p: [...x.p] }));
  const curve = (k: number) => {
    const seg = out[k];
    if (!seg || k === 0 || seg.c === "M" || seg.c === "Z") return false;
    const a = end(out[k - 1].c === "Z" ? out[0] : out[k - 1]), b = end(seg);
    if (seg.c === "C") {
      out[k] = { c: "L", p: [b.x, b.y] };
      return false;
    }
    out[k] = { c: "C", p: [a.x + (b.x - a.x) / 3, a.y + (b.y - a.y) / 3, a.x + ((b.x - a.x) * 2) / 3, a.y + ((b.y - a.y) * 2) / 3, b.x, b.y] };
    return true;
  };
  const smooth = (s.c === "C") || out[i + 1]?.c === "C";
  if (smooth) {
    if (out[i].c === "C") curve(i);
    if (out[i + 1]?.c === "C") curve(i + 1);
    return out;
  }
  const inMade = curve(i);
  const outMade = curve(i + 1);
  const made = inMade || outMade;
  if (!made) return segs;
  // 부드럽게: 앵커를 지나는 접선이 이어지게 두 조절점을 한 줄로
  const a = end(out[i]);
  const inC = out[i].c === "C" ? out[i] : null, outC = out[i + 1]?.c === "C" ? out[i + 1] : null;
  if (inC && outC) {
    const dx = (outC.p[0] - inC.p[2]) / 2, dy = (outC.p[1] - inC.p[3]) / 2;
    inC.p[2] = a.x - dx; inC.p[3] = a.y - dy;
    outC.p[0] = a.x + dx; outC.p[1] = a.y + dy;
  }
  return out;
}

/* ---------- 도형 ---------- */

export type ShapePreset = "triangle" | "diamond" | "pentagon" | "hexagon" | "star" | "rounded" | "cross";
export const SHAPES: ShapePreset[] = ["triangle", "diamond", "pentagon", "hexagon", "star", "rounded", "cross"];

const poly = (pts: Pt[]) => formatPath([{ c: "M", p: [pts[0].x, pts[0].y] }, ...pts.slice(1).map((q): Seg => ({ c: "L", p: [q.x, q.y] })), { c: "Z", p: [] }]);

function regular(b: Box, count: number, inner = 1): Pt[] {
  const cx = b.x + b.w / 2, cy = b.y + b.h / 2;
  const pts: Pt[] = [];
  const total = inner === 1 ? count : count * 2;
  for (let k = 0; k < total; k++) {
    const r = inner !== 1 && k % 2 ? inner : 1;
    const a = -Math.PI / 2 + (k * 2 * Math.PI) / total;
    pts.push({ x: cx + (Math.cos(a) * b.w * r) / 2, y: cy + (Math.sin(a) * b.h * r) / 2 });
  }
  return pts;
}

export function rectD(b: Box): string {
  return poly([{ x: b.x, y: b.y }, { x: b.x + b.w, y: b.y }, { x: b.x + b.w, y: b.y + b.h }, { x: b.x, y: b.y + b.h }]);
}

export function ellipseD(b: Box): string {
  const k = 0.5522847498, cx = b.x + b.w / 2, cy = b.y + b.h / 2, rx = b.w / 2, ry = b.h / 2;
  return formatPath([
    { c: "M", p: [cx + rx, cy] },
    { c: "C", p: [cx + rx, cy + ry * k, cx + rx * k, cy + ry, cx, cy + ry] },
    { c: "C", p: [cx - rx * k, cy + ry, cx - rx, cy + ry * k, cx - rx, cy] },
    { c: "C", p: [cx - rx, cy - ry * k, cx - rx * k, cy - ry, cx, cy - ry] },
    { c: "C", p: [cx + rx * k, cy - ry, cx + rx, cy - ry * k, cx + rx, cy] },
    { c: "Z", p: [] },
  ]);
}

export function shapeD(shape: ShapePreset, b: Box): string {
  if (shape === "triangle") return poly([{ x: b.x + b.w / 2, y: b.y }, { x: b.x + b.w, y: b.y + b.h }, { x: b.x, y: b.y + b.h }]);
  if (shape === "diamond") return poly([{ x: b.x + b.w / 2, y: b.y }, { x: b.x + b.w, y: b.y + b.h / 2 }, { x: b.x + b.w / 2, y: b.y + b.h }, { x: b.x, y: b.y + b.h / 2 }]);
  if (shape === "pentagon") return poly(regular(b, 5));
  if (shape === "hexagon") return poly(regular(b, 6));
  if (shape === "star") return poly(regular(b, 5, 0.42));
  if (shape === "cross") {
    const t = Math.min(b.w, b.h) / 3, cx = b.x + b.w / 2, cy = b.y + b.h / 2;
    return poly([
      { x: cx - t / 2, y: b.y }, { x: cx + t / 2, y: b.y }, { x: cx + t / 2, y: cy - t / 2 }, { x: b.x + b.w, y: cy - t / 2 },
      { x: b.x + b.w, y: cy + t / 2 }, { x: cx + t / 2, y: cy + t / 2 }, { x: cx + t / 2, y: b.y + b.h }, { x: cx - t / 2, y: b.y + b.h },
      { x: cx - t / 2, y: cy + t / 2 }, { x: b.x, y: cy + t / 2 }, { x: b.x, y: cy - t / 2 }, { x: cx - t / 2, y: cy - t / 2 },
    ]);
  }
  // 둥근 네모
  const r = Math.min(b.w, b.h) * 0.18, k = 0.5522847498 * r;
  const { x, y, w, h } = b;
  return formatPath([
    { c: "M", p: [x + r, y] }, { c: "L", p: [x + w - r, y] }, { c: "C", p: [x + w - r + k, y, x + w, y + r - k, x + w, y + r] },
    { c: "L", p: [x + w, y + h - r] }, { c: "C", p: [x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h] },
    { c: "L", p: [x + r, y + h] }, { c: "C", p: [x + r - k, y + h, x, y + h - r + k, x, y + h - r] },
    { c: "L", p: [x, y + r] }, { c: "C", p: [x, y + r - k, x + r - k, y, x + r, y] }, { c: "Z", p: [] },
  ]);
}

/** 펜으로 찍은 점들 → d. */
export function penD(points: Pt[], closed: boolean): string {
  return formatPath([{ c: "M", p: [points[0].x, points[0].y] }, ...points.slice(1).map((q): Seg => ({ c: "L", p: [q.x, q.y] })), ...(closed ? [{ c: "Z", p: [] } as Seg] : [])]);
}
