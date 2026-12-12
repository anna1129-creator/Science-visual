import { describe, expect, it } from "vitest";
import { linkStatus, makeLink } from "./links";
import { artPlace, cutPhoto, makeScene, NUMBER, neighbour, removeScene, replaceArt, sceneName, splitScenes, swapScenes, TITLE, withBoxes } from "./scenes";
import type { ArrowLayer, ImageLayer, Layer, Scene, SceneArt, TextLayer } from "./types";

const base = { name: "", visible: true, locked: false, opacity: 1 };
const rect = (id: string, x: number, y: number, w: number, h: number, extra: Partial<Layer> = {}): Layer => ({ ...base, id, kind: "rect", x, y, w, h, color: "#000000", width: 0, fill: "#ffcc00", ...extra }) as Layer;
const text = (id: string, x: number, value: string, scene: string, name = ""): TextLayer => ({ ...base, id, name, kind: "text", x, y: 0, text: value, size: 10, color: "#000000", bold: false, italic: false, font: "arial", background: null, scene });
const art = (group: string, x: number): SceneArt => ({ group, name: "", x, y: 50, r: 20, half: null, alone: false, shape: "cube", metal: "Au", shell: false, porous: false, cavity: false, seed: false, vessel: "", parts: [], hand: "right", values: {}, yaw: null, pitch: null });
const scene = (n: number): Scene => ({ id: `s${n}`, name: `단계 ${n}`, kind: "step", x: n * 100, y: 0, w: 90, h: 90, chain: true, arts: [art(`g${n}`, n * 100 + 40)] });

/** 세 단계: 번호 · 이름 · 그림, 그리고 1→2→3 화살표. */
function figure() {
  const layers: Layer[] = [];
  for (const n of [1, 2, 3]) {
    layers.push(text(`n${n}`, n * 100, String(n), `s${n}`, NUMBER), text(`t${n}`, n * 100 + 20, `이름${n}`, `s${n}`),
      rect(`a${n}`, n * 100 + 20, 30, n === 2 ? 30 : 40, 40, { scene: `s${n}`, group: `g${n}` }));
  }
  const links = [2, 3].flatMap((n) => {
    const arrow: ArrowLayer = { ...base, id: `r${n}`, kind: "arrow", x1: n * 100 - 35, y1: 50, x2: n * 100 + 15, y2: 50, color: "#000000", width: 2, head: 5, dash: false, both: false };
    layers.push(arrow);
    return [makeLink(`k${n}s`, arrow, layers.find((l) => l.id === `a${n - 1}`)!, "start", { cal: null }), makeLink(`k${n}e`, arrow, layers.find((l) => l.id === `a${n}`)!, "end", { cal: null })];
  });
  return { layers, links, scenes: [1, 2, 3].map(scene) };
}
const at = (p: ReturnType<typeof figure>, id: string) => p.layers.find((l) => l.id === id)!;

describe("장면", () => {
  it("순서를 바꾸면 내용만 자리를 바꾸고 번호와 화살표는 제자리에 남는다", () => {
    const before = figure();
    const out = swapScenes(before, "s1", "s2", null) as ReturnType<typeof figure>;
    expect(out.scenes.map((s) => s.id)).toEqual(["s2", "s1", "s3"]);
    expect(at(out, "a2")).toMatchObject({ x: 120 });
    expect(at(out, "n2")).toMatchObject({ x: 100, text: "1" });
    expect(at(out, "n1")).toMatchObject({ x: 200, text: "2" });
    expect(at(out, "r2")).toEqual(at(before, "r2"));
    expect(out.links.find((k) => k.id === "k2s")!.to).toBe("a2");
    expect(out.links.every((k) => linkStatus(k, out.layers, { cal: null }) === "ok")).toBe(true);
    expect(out.scenes[0].arts[0].x).toBe(140);
    expect(neighbour(out.scenes, "s2", 1)!.id).toBe("s1");
  });

  it("가운데 장면을 빼면 뒤 장면이 자리와 번호를 채우고 남는 화살표가 없다", () => {
    const out = removeScene(figure(), "s2", null) as ReturnType<typeof figure>;
    expect(out.scenes.map((s) => s.id)).toEqual(["s1", "s3"]);
    expect(at(out, "a3")).toMatchObject({ x: 220 });
    expect(at(out, "n3")).toMatchObject({ text: "2" });
    expect(out.layers.filter((l) => l.kind === "arrow").map((l) => l.id)).toEqual(["r2"]);
    expect(out.links.map((k) => k.to)).toEqual(["a1", "a3"]);
    expect(out.links.every((k) => linkStatus(k, out.layers, { cal: null }) === "ok")).toBe(true);
  });

  it("그림을 다시 그려도 그 장면만 바뀌고 화살표는 새 윤곽에 붙는다", () => {
    const before = figure();
    const out = replaceArt(before, "s2", { ...art("g2", 240), metal: "Ag" }, [rect("p1", 210, 20, 60, 60), rect("p2", 215, 25, 10, 10)], "p1", null) as ReturnType<typeof figure>;
    const fresh = out.layers.filter((l) => l.group === "g2");
    expect(fresh).toHaveLength(2);
    expect(fresh.every((l) => l.scene === "s2" && !["p1", "p2"].includes(l.id))).toBe(true);
    expect(out.layers.filter((l) => l.scene !== "s2")).toEqual(before.layers.filter((l) => l.scene !== "s2"));
    expect(out.links.find((k) => k.id === "k2e")!.to).toBe(fresh[0].id);
    expect(out.links.every((k) => linkStatus(k, out.layers, { cal: null }) === "ok")).toBe(true);
    expect(out.scenes[1].arts[0].metal).toBe("Ag");
  });

  it("옮기고 키운 그림은 그 자리와 크기로 다시 그린다", () => {
    const a = art("g", 100);
    a.box = [80, 30, 40, 40];
    expect(artPlace(a, { x: 80, y: 30, w: 40, h: 40 })).toEqual({ x: 100, y: 50, r: 20 });
    expect(artPlace(a, { x: 180, y: 130, w: 80, h: 80 })).toEqual({ x: 220, y: 170, r: 40 });
  });

  it("빈 곳을 기준으로 나누고, 작은 글자는 가까운 장면에 붙인다", () => {
    const layers = [rect("bg", 0, 0, 1000, 1000), ...[[0, 0], [1, 0], [0, 1], [1, 1]].flatMap(([c, r]) => [
      rect(`big${c}${r}`, 50 + c * 500, 80 + r * 500, 350, 300), rect(`near${c}${r}`, 60 + c * 500, 40 + r * 500, 20, 20)])];
    const groups = splitScenes(layers, 1000, 1000, null);
    expect(groups.map((g) => g.sort())).toEqual(["00", "10", "01", "11"].map((k) => [`big${k}`, `near${k}`]));
    expect(splitScenes([rect("a", 0, 0, 300, 300)], 1000, 1000, null)).toEqual([]);
  });

  it("장면 이름은 그림에 적힌 제목을 따라간다", () => {
    const layers = [text("t", 0, "새 제목", "s1", TITLE), text("u", 0, "다른 글자", "s1")];
    expect(sceneName(scene(1), layers)).toBe("새 제목");
    expect(sceneName(scene(1), layers.slice(1))).toBe("단계 1");
  });

  it("처음 연 문서는 그림 상자를 적어 두고, 순서를 바꾸면 상자도 같이 간다", () => {
    const start = figure(), p = { ...start, scenes: withBoxes(start, null) };
    expect(p.scenes[0].arts[0].box).toEqual([120, 30, 40, 40]);
    expect(swapScenes(p, "s1", "s2", null).scenes[1].arts[0].box).toEqual([220, 30, 40, 40]);
  });

  it("사진 한 장을 칸마다의 조각으로 바꿔도 자리가 그대로다", () => {
    const photo = { ...base, id: "ph", kind: "image", src: "aa", role: "photo", x: 100, y: 50, w: 400, h: 200, rotation: 0, flip_h: false, flip_v: false } as ImageLayer;
    const out = cutPhoto([rect("under", 0, 0, 5, 5), photo, rect("over", 9, 9, 5, 5)], photo, [{ src: "b", x: 0, y: 0, w: 0.25, h: 1 }, { src: "c", x: 0.5, y: 0.5, w: 0.5, h: 0.5 }]);
    expect(out.map((l) => l.kind)).toEqual(["rect", "image", "image", "rect"]);
    expect(out[2]).toMatchObject({ src: "c", x: 300, y: 150, w: 200, h: 100 });
    expect(cutPhoto([photo], photo, [])).toEqual([photo]);
  });

  it("고른 것을 장면으로 묶으면 요소가 그 장면의 것이 된다", () => {
    const made = makeScene({ layers: [rect("a", 10, 10, 20, 20), rect("b", 50, 10, 20, 20)], links: [], scenes: [] }, ["a"], "첫 장면", null)!;
    expect(made.part.layers.map((l) => l.scene ?? null)).toEqual([made.id, null]);
    expect(made.part.scenes[0]).toMatchObject({ name: "첫 장면", x: 10, w: 20, chain: false });
  });
});
