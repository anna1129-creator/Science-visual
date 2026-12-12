/** 장면마다 따로 그림 한 장: 큰 그림의 장면을 자기 종이를 가진 독립된 그림으로 만든다. 원래 그림은 그대로 남는다. */
import { figures, imageDocs } from "@/lib/api/endpoints";
import { layerBox, moveLayer, movePoint, shiftLayer, unionBox } from "./geometry";
import { layersOf, moveScene, sceneBox, sceneName, withBoxes } from "./scenes";
import { transformLayer } from "./transform";
import { emptySpec, NEUTRAL, type ImageDoc, type ImageEditSpec, type Layer, type Scene } from "./types";

/** 새 종이의 긴 변(픽셀). 선 · 글자 · 도형은 커져도 흐려지지 않는다. */
const LONG = 1600;
const MARGIN = 0.07;

/** 크기를 k 배로(선 굵기 · 화살촉 · 축척 막대까지). 글자와 자리는 transformLayer 가 한다. */
function grow(layer: Layer, k: number): Layer {
  const l = transformLayer(layer, { kind: "scale", ox: 0, oy: 0, sx: k, sy: k });
  if (l.kind === "line" || l.kind === "arrow") return { ...l, width: Math.min(500, l.width * k), head: Math.min(1000, l.head * k) };
  if (l.kind === "rect" || l.kind === "ellipse" || l.kind === "path" || l.kind === "inset") return { ...l, width: Math.min(500, l.width * k) };
  if (l.kind === "scale_bar") return { ...l, thickness: Math.min(1000, l.thickness * k), label_size: Math.max(4, Math.min(2000, l.label_size * k)) };
  if (l.kind === "image" && l.look) return { ...l, look: { ...l.look, size: Math.max(1, Math.min(5000, l.look.size * k)) } };
  return l;
}

/** 빈 종이 위에 그린 그림의 장면 → 새 종이 크기와 그 위에 놓인 요소들. */
export function scenePage(spec: ImageEditSpec, scene: Scene): { width: number; height: number; spec: ImageEditSpec } {
  const cal = spec.calibration;
  const own = layersOf(spec.layers, scene.id);
  const b = unionBox(own.filter((l) => l.visible).map((l) => layerBox(l, cal))) ?? sceneBox(scene, spec.layers, cal);
  const pad = Math.max(b.w, b.h) * MARGIN;
  const k = LONG / (Math.max(b.w, b.h) + pad * 2);
  const at = (x: number, y: number) => ({ x: (x - b.x + pad) * k, y: (y - b.y + pad) * k });
  const start = at(0, 0);
  const layers = own.map((l) => shiftLayer(grow(l, k), start.x, start.y));
  const ids = new Set(own.map((l) => l.id));
  const moved = moveScene(scene, at);
  const arts = moved.arts.map((a, i) => ({ ...a, r: a.r * k, box: null, x: at(scene.arts[i].x, scene.arts[i].y).x, y: at(scene.arts[i].x, scene.arts[i].y).y }));
  const next: ImageEditSpec = { ...emptySpec(), content: spec.content, dpi: spec.dpi, paper: spec.paper, layers, links: spec.links.filter((l) => ids.has(l.from) && ids.has(l.to)),
    calibration: cal ? { ...cal, pixel_size: cal.pixel_size / k } : null, scenes: [{ ...moved, chain: false, arts }] };
  return { width: Math.round((b.w + pad * 2) * k), height: Math.round((b.h + pad * 2) * k), spec: { ...next, scenes: withBoxes(next, next.calibration) } };
}

/** 바탕이 사진인 그림의 장면: 같은 원본에서 그 자리만 잘라 낸다(픽셀을 다시 계산하지 않음). */
export function photoPage(spec: ImageEditSpec, scene: Scene, size: { width: number; height: number }): ImageEditSpec {
  const b = sceneBox(scene, spec.layers, spec.calibration);
  const x = Math.max(0, b.x), y = Math.max(0, b.y);
  const crop = { kind: "crop" as const, x, y, w: Math.max(1, Math.min(size.width, b.x + b.w) - x), h: Math.max(1, Math.min(size.height, b.y + b.h) - y) };
  const own = layersOf(spec.layers, scene.id), ids = new Set(own.map((l) => l.id));
  return { ...spec, origin: null, ops: [...spec.ops, crop], layers: own.map((l) => moveLayer(l, crop, size.width, size.height)), links: spec.links.filter((l) => ids.has(l.from) && ids.has(l.to)),
    scenes: [{ ...moveScene(scene, (px, py) => movePoint({ x: px, y: py }, crop, size.width, size.height)), chain: false }] };
}

/** 한 색 종이를 원본으로 올린다. */
export async function paperAsset(projectId: number, width: number, height: number, color = "#ffffff") {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, width, height);
  const blob = await new Promise<Blob>((ok, fail) => canvas.toBlob((b) => (b ? ok(b) : fail(new Error("canvas"))), "image/png"));
  return figures.upload(projectId, new File([blob], "page.png", { type: "image/png" }));
}

/** 고른 장면마다 그림 한 장씩 만든다. 같은 묶음 번호(set)를 적어 두어 서로 오갈 수 있다. */
export async function makePages(doc: ImageDoc, spec: ImageEditSpec, size: { width: number; height: number }, blankBase: boolean, only: string[] | null, onStep?: (done: number, all: number) => void): Promise<ImageDoc[]> {
  const chosen = spec.scenes.filter((s) => !only || only.includes(s.id));
  const made: ImageDoc[] = [];
  for (const scene of chosen) {
    const index = spec.scenes.indexOf(scene) + 1;
    const title = sceneName(scene, spec.layers);
    const name = `${index}. ${title} — ${doc.name}`.slice(0, 120);
    const set = { of: doc.id, index, name: title.slice(0, 120) };
    onStep?.(made.length, chosen.length);
    if (blankBase) {
      const page = scenePage(spec, scene);
      const asset = await paperAsset(doc.project_id, page.width, page.height);
      const fresh = await imageDocs.create(doc.project_id, name, asset.id);
      made.push(await imageDocs.save(fresh.id, name, { ...page.spec, set }));
    } else {
      const fresh = await imageDocs.create(doc.project_id, name, doc.asset_id);
      made.push(await imageDocs.save(fresh.id, name, { ...photoPage(spec, scene, size), set }));
    }
  }
  onStep?.(chosen.length, chosen.length);
  return made;
}

/** 같은 그림에서 나온 그림들(원래 그림이 맨 앞). 장면마다 가장 최근에 만든 것 하나. */
export function pagesOf(all: ImageDoc[], of: number): { whole: ImageDoc | undefined; pages: ImageDoc[] } {
  const latest = new Map<number, ImageDoc>();
  for (const d of [...all].sort((a, b) => a.id - b.id)) if (d.spec.set?.of === of) latest.set(d.spec.set.index, d);
  return { whole: all.find((d) => d.id === of), pages: [...latest.entries()].sort((a, b) => a[0] - b[0]).map(([, d]) => d) };
}

export const paperToned = (spec: ImageEditSpec) => JSON.stringify(spec.adjust) !== JSON.stringify(NEUTRAL);
