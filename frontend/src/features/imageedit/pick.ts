/** 여러 요소 한꺼번에 고르기(끌어서 네모 · 같은 것 모두)와 앞뒤 순서 바꾸기. */
import { layerBox, type Box } from "./geometry";
import { withGroups } from "./links";
import { mainColor } from "./naming";
import type { Calibration, Layer } from "./types";

/** 끌어서 그린 네모 안에 다 들어온 요소(숨김 · 잠금은 빼고, 묶음은 묶음째). 걸친 것은 빼서 큰 바탕이 같이 잡히지 않게. */
export function inBox(layers: Layer[], box: Box, cal: Calibration | null): string[] {
  const ids = layers.filter((l) => {
    if (!l.visible || l.locked) return false;
    const b = layerBox(l, cal);
    return b.x >= box.x && b.y >= box.y && b.x + b.w <= box.x + box.w && b.y + b.h <= box.y + box.h;
  }).map((l) => l.id);
  return ids.length ? withGroups(ids, layers) : ids;
}

export type SameHow = "color" | "kind" | "both" | "textSize";

/** 고른 것과 같은 요소 모두(고른 것 포함). color 는 보이는 주된 색(칠한 모양은 칠 색). */
export function sameAs(layers: Layer[], chosen: Layer[], how: SameHow): string[] {
  const key = (l: Layer): string | null => {
    const color = mainColor(l);
    if (how === "kind") return l.kind;
    if (how === "color") return color;
    if (how === "both") return color && `${l.kind} ${color} ${"fill" in l && l.fill ? 1 : 0}`;
    return l.kind === "text" ? String(Math.round(l.size * 2) / 2) : null;
  };
  const wanted = new Set(chosen.map(key).filter((k): k is string => k !== null));
  return layers.filter((l) => !l.locked && l.visible && wanted.has(key(l) ?? "\0")).map((l) => l.id);
}

export type OrderHow = "front" | "forward" | "backward" | "back";

/** 고른 것들의 앞뒤 순서(목록 뒤쪽이 앞). 한 칸 옮기기는 고른 것끼리의 순서를 지킨다. */
export function reorder(layers: Layer[], ids: string[], how: OrderHow): Layer[] {
  const on = new Set(ids);
  const chosen = layers.filter((l) => on.has(l.id)), rest = layers.filter((l) => !on.has(l.id));
  if (!chosen.length || !rest.length) return layers;
  if (how === "front") return [...rest, ...chosen];
  if (how === "back") return [...chosen, ...rest];
  const out = [...layers];
  const step = how === "forward" ? 1 : -1;
  for (let n = 0; n < out.length; n++) {
    const i = step > 0 ? out.length - 1 - n : n;
    const j = i + step;
    if (j < 0 || j >= out.length || !on.has(out[i].id) || on.has(out[j].id)) continue;
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}
