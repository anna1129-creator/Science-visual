import { describe, expect, it } from "vitest";
import type { Scene, SceneObject } from "@/lib/api/types";
import { objectAt } from "@/features/editor/animation/evaluate";
import { changeIn, forkIn, onlyHere, retitle, shownIn, stateIn, videoScenes } from "./sceneObjects";

const obj = (id: string): SceneObject => ({ id, name: id, type: "geometry", parent_id: null, visible: true, locked: false, transform: { position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1] }, opacity: 1 }) as unknown as SceneObject;
const key = (time: number, x: number, visible = true) => ({ time, position: [x, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1], opacity: 1, visible });
/** 세 장면(0~4, 4~8, 8~12초). a 는 0→12초 내내 움직이고, b 는 멈춰 있다. */
const scene = (): Scene => ({ objects: [obj("a"), obj("b")], animation: {
  duration: 12, fps: 30, interpolation: "smooth", camera: [], tracks: [{ object_id: "a", transform: [key(0, 0), key(12, 120)], color_range: [] }], data_time: {}, particles: [],
  captions: [0.5, 4, 8].map((start, i) => ({ start, end: [4, 8, 12][i], title: `장면${i + 1}`, subtitle: "", place: "lower_left" })) } }) as unknown as Scene;
const at = (s: Scene, id: string, t: number) => objectAt(s.animation.tracks.find((x) => x.object_id === id), s.objects.find((o) => o.id === id)!, t, "smooth");

describe("영상 장면 속 물체", () => {
  it("자막마다 장면 하나, 빈틈없이 이어진다", () => {
    expect(videoScenes(scene().animation).map((s) => [s.title, s.start, s.end])).toEqual([["장면1", 0, 4], ["장면2", 4, 8], ["장면3", 8, 12]]);
  });

  it("한 장면에서만 바뀌고 다른 장면의 움직임은 그대로다", () => {
    const before = scene(), two = videoScenes(before.animation)[1];
    const after = changeIn(before, "a", two, { scale: 2, opacity: 0.5, position: [stateIn(before, before.objects[0], two).position[0], 30, 0] });
    for (const t of [0, 1, 2.5, 3.9, 8.01, 9, 11, 12]) {
      expect(Math.abs(at(after, "a", t).position[0] - at(before, "a", t).position[0])).toBeLessThan(0.6); // 120 중 0.5% 아래
      expect(at(after, "a", t)).toMatchObject({ scale: [1, 1, 1], opacity: 1 });
    }
    for (const t of [4, 5, 6.5, 7.9]) {
      expect(at(after, "a", t).scale[0]).toBeCloseTo(2);
      expect(at(after, "a", t).opacity).toBeCloseTo(0.5);
      expect(at(after, "a", t).position[1]).toBeCloseTo(30);
      expect(Math.abs(at(after, "a", t).position[0] - at(before, "a", t).position[0])).toBeLessThan(0.6);
    }
    expect(at(after, "b", 5)).toEqual(at(before, "b", 5));
    const times = after.animation.tracks[0].transform.map((k) => k.time);
    expect(new Set(times).size).toBe(times.length);
    // 같은 장면을 또 고쳐도 키가 계속 늘지 않는다
    expect(changeIn(after, "a", two, { scale: 3 }).animation.tracks[0].transform.length).toBe(times.length);
  });

  it("숨기고 다시 켤 수 있다", () => {
    const s = scene(), [one, two] = videoScenes(s.animation);
    const off = changeIn(s, "b", two, { visible: false });
    expect([shownIn(off, off.objects[1], one), shownIn(off, off.objects[1], two)]).toEqual([true, false]);
    expect(shownIn(changeIn(off, "b", two, { visible: true }), off.objects[1], two)).toBe(true);
  });

  it("이 장면 전용 복사본은 이 장면에만 나오고 원래 것은 여기서만 숨는다", () => {
    const s = scene(), all = videoScenes(s.animation), fork = forkIn(s, "b", all[2], "b (장면 3)");
    const copy = fork.scene.objects.find((o) => o.id === fork.id)!, old = fork.scene.objects.find((o) => o.id === "b")!;
    expect(all.map((x) => shownIn(fork.scene, copy, x))).toEqual([false, false, true]);
    expect(all.map((x) => shownIn(fork.scene, old, x))).toEqual([true, true, false]);
    expect([onlyHere(fork.scene, copy, all[2], all), onlyHere(s, s.objects[1], all[2], all)]).toEqual([true, false]);
  });

  it("앞 장면에서 사라지는 짧은 동안은 다음 장면의 물체로 치지 않고, 함께 바뀐다", () => {
    const s = scene(), all = videoScenes(s.animation);
    s.animation.tracks.push({ object_id: "b", color_range: [], transform: [key(0, 0), key(4, 0), { ...key(4.4, 0), opacity: 0 }, { ...key(4.44, 0, false), opacity: 0 }] } as never);
    const b = s.objects[1];
    expect(all.map((x) => shownIn(s, b, x))).toEqual([true, false, false]);
    expect(onlyHere(s, b, all[0], all)).toBe(true);
    const after = changeIn(s, "b", all[0], { scale: 2 }, true);
    expect(after.animation.tracks[1].transform.map((k) => [k.time, k.scale[0], k.opacity])).toEqual([[0, 2, 1], [4, 2, 1], [4.4, 2, 0], [4.44, 2, 0]]);
  });

  it("장면 제목은 그 장면 자막만 바꾼다", () => {
    const s = scene();
    expect(retitle(s.animation, videoScenes(s.animation)[1], { title: "새 제목" }).captions!.map((c) => c.title)).toEqual(["장면1", "새 제목", "장면3"]);
  });
});
