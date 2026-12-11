import { describe, expect, it } from "vitest";
import type { Scene } from "@/lib/api/types";
import { normalizeScene } from "../state/defaults";
import { mergeRecording, simplify, toKeys, type Sample } from "./recording";

const sample = (t: number, x: number, objX = 0): Sample => ({
  t, camera: { position: [x, 0, 5], target: [0, 0, 0], fov: 50 },
  objects: { a: { position: [objX, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1] }, b: { position: [0, 1, 0], rotation: [0, 0, 0], scale: [1, 1, 1] } },
});
const scene = (): Scene => normalizeScene({
  objects: [
    { id: "a", name: "A", type: "geometry", shape: { kind: "sphere", size: [1, 1, 1] } },
    { id: "b", name: "B", type: "geometry", shape: { kind: "box", size: [1, 1, 1] } },
  ],
} as unknown as Scene);

describe("녹화 → 키프레임", () => {
  it("직선 구간은 양 끝만, 꺾인 곳은 남긴다", () => {
    const times = [0, 1, 2, 3, 4];
    const values = [[0], [1], [2], [1], [0]];
    expect(simplify(times, values, [0.01])).toEqual([0, 2, 4]);
    expect(simplify(times, [[0], [1], [2], [3], [4]], [0.01])).toEqual([0, 4]);
  });

  it("움직인 카메라 · 물체만 키를 만들고, 시각은 타임라인 시작 시각부터", () => {
    const samples = [0, 1, 2, 3, 4].map((i) => sample(i / 2, i <= 2 ? i : 4 - i, i * 0.5));
    const rec = toKeys(samples, 3, 5, scene());
    expect(rec.camera.map((k) => k.time)).toEqual([3, 4, 5]);
    expect(rec.tracks.map((t) => t.object_id)).toEqual(["a"]);
    expect(rec.tracks[0].transform.map((k) => k.time)).toEqual([3, 5]);
    expect(rec.seconds).toBe(2);
  });

  it("타임라인에 넣을 때 그 구간의 옛 키는 바꾸고 길이를 늘린다", () => {
    const base = scene();
    base.animation = { ...base.animation, duration: 4, camera: [
      { time: 1, position: [1, 1, 1], target: [0, 0, 0], fov: 50 }, { time: 3.5, position: [2, 2, 2], target: [0, 0, 0], fov: 50 }] };
    const rec = toKeys([0, 1, 2].map((i) => sample(i, i * 2, i)), 3, 5, base);
    const out = mergeRecording(base, rec, 3);
    expect(out.animation.duration).toBe(5);
    expect(out.animation.camera.map((k) => k.time)).toEqual([1, 3, 5]);
    expect(out.animation.tracks.find((t) => t.object_id === "a")?.transform.length).toBe(2);
  });
});
