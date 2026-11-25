import { describe, expect, it } from "vitest";
import type { Animation, Dataset, ObjectTrack, SceneObject, Series } from "@/lib/api/types";
import { emptyAnimation, emptyScene, geometryObject } from "../state/defaults";
import { cameraAt, captionsAt, dataStep, growAt, ease, evaluateScene, frameTimes, objectAt, pruneAnimation, rangeAt, snapTime } from "./evaluate";
import { addCameraKey, addObjectKey, addRangeKey, lastKeyTime, objectKey, removeCameraKey, removeObjectKey, removeRangeKey, setParticles, stepCounts } from "./keys";
import { chains, positionsAt } from "./particles";

/** backend/tests/test_render_core.py 와 같은 값. */
const CAM: Animation["camera"] = [
  { time: 0, position: [0, 0, 10], target: [0, 0, 0], fov: 50 },
  { time: 2, position: [10, 0, 0], target: [0, 2, 0], fov: 30 },
];

describe("timeline (same values as the server tests)", () => {
  it("frame times", () => {
    expect(frameTimes(1, 4)).toEqual([0, 0.25, 0.5, 0.75]);
    expect(frameTimes(0.01, 30)).toEqual([0]);
    expect(snapTime(0.34, 30)).toBeCloseTo(10 / 30);
  });

  it("ease", () => {
    expect(ease(0.5, "linear")).toBe(0.5);
    expect(ease(0.5, "smooth")).toBe(0.5);
    expect(ease(0.25, "smooth")).toBeCloseTo(0.15625);
    expect(ease(2, "linear")).toBe(1);
  });

  it("camera between keys, holds outside, falls back", () => {
    const anim = { ...emptyAnimation(), camera: CAM, interpolation: "linear" as const };
    const c = cameraAt(anim, 1, null)!;
    expect(c.position.map((v) => +v.toFixed(6))).toEqual([5, 0, 5]);
    expect(c.target[1]).toBeCloseTo(1);
    expect(c.fov).toBeCloseTo(40);
    expect(cameraAt({ ...anim, interpolation: "smooth" }, 0.5, null)!.position[0]).toBeCloseTo(10 * 0.15625);
    expect(cameraAt(anim, -1, null)!.position).toEqual([0, 0, 10]);
    expect(cameraAt(anim, 5, null)!.fov).toBe(30);
    expect(cameraAt(emptyAnimation(), 1, { position: [1, 1, 1], target: [0, 0, 0], fov: 50 })!.position).toEqual([1, 1, 1]);
  });

  it("object keys interpolate, visibility holds the previous key", () => {
    const obj = geometryObject("box", "b");
    const track: ObjectTrack = {
      object_id: obj.id,
      transform: [
        { time: 0, position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1], opacity: 1, visible: true },
        { time: 1, position: [2, 0, 0], rotation: [0, 90, 0], scale: [3, 1, 1], opacity: 0, visible: false },
      ],
      color_range: [{ time: 0, min: 0, max: 10 }, { time: 4, min: 2, max: 6 }],
    };
    const mid = objectAt(track, obj, 0.5, "linear");
    expect(mid).toEqual({ position: [1, 0, 0], rotation: [0, 45, 0], scale: [2, 1, 1], opacity: 0.5, visible: true });
    expect(objectAt(track, obj, 1, "linear").visible).toBe(false);
    expect(objectAt(undefined, obj, 3, "linear").position).toEqual([0, 0, 0]);
    expect(rangeAt(track, 2, "linear")).toEqual([1, 8]);
  });

  it.each([
    [0.0, { enabled: false }, 5, 3, 3],
    [0.0, { enabled: true, steps_per_second: 2 }, 5, 3, 0],
    [0.49, { enabled: true, steps_per_second: 2 }, 5, 0, 0],
    [0.5, { enabled: true, steps_per_second: 2 }, 5, 0, 1],
    [0.1 * 3, { enabled: true, steps_per_second: 10 }, 5, 0, 3],
    [9.0, { enabled: true, steps_per_second: 1, start_step: 1 }, 5, 0, 4],
    [9.0, { enabled: true, steps_per_second: 1, start_step: 1, loop: true }, 5, 0, 2],
    [1.0, { enabled: true, steps_per_second: 1, start_step: 9 }, 5, 0, 4],
    [5.0, { enabled: true, steps_per_second: 1 }, 1, 0, 0],
  ])("data step at %s s holds real steps", (t, partial, count, own, expected) => {
    const dataTime = Object.assign({ enabled: false, steps_per_second: 1, start_step: 0, loop: false }, partial);
    expect(dataStep(dataTime, t, count, own)).toBe(expected);
  });
});

describe("evaluateScene", () => {
  it("applies keys without touching the original scene", () => {
    const box = { ...geometryObject("box", "b"), id: "b" } as SceneObject;
    const scene = {
      ...emptyScene(),
      objects: [box],
      animation: {
        ...emptyAnimation(),
        interpolation: "linear" as const,
        tracks: [{ object_id: "b", transform: [
          { time: 0, position: [0, 0, 0] as [number, number, number], rotation: [0, 0, 0] as [number, number, number], scale: [1, 1, 1] as [number, number, number], opacity: 1, visible: true },
          { time: 2, position: [4, 0, 0] as [number, number, number], rotation: [0, 0, 0] as [number, number, number], scale: [1, 1, 1] as [number, number, number], opacity: 1, visible: true },
        ], color_range: [] }],
      },
    };
    const at1 = evaluateScene(scene, 1, {});
    expect(at1.objects[0].transform.position).toEqual([2, 0, 0]);
    expect(scene.objects[0].transform.position).toEqual([0, 0, 0]);
  });

  it("prunes tracks of deleted objects", () => {
    const scene = { ...emptyScene(), animation: { ...emptyAnimation(), tracks: [{ object_id: "gone", transform: [], color_range: [] }] } };
    expect(pruneAnimation(scene).animation.tracks).toEqual([]);
    const kept = { ...scene, objects: [{ ...geometryObject("box", "b"), id: "gone" }] };
    expect(pruneAnimation(kept)).toBe(kept);
  });
});

describe("particles (same values as the server tests)", () => {
  it("chains and positions along integration time", () => {
    expect(chains([0, 1, 1, 2, 5, 6])).toEqual([[0, 1, 2], [5, 6]]);
    const points = [0, 0, 0, 1, 0, 0, 3, 0, 0];
    const tau = [0, 1, 2];
    expect(Array.from(positionsAt(points, tau, [0, 1, 1, 2], 1, 1.5))).toEqual([2, 0, 0]);
    expect(Array.from(positionsAt(points, tau, [0, 1, 1, 2], 2, 0)).filter((_, i) => i % 3 === 0)).toEqual([0, 1]);
    expect(positionsAt(points, tau, [0, 1, 1, 2], 1, 2.5)[0]).toBeCloseTo(0.5);
  });

  it("backward branch moves downstream, degenerate lines are skipped", () => {
    expect(positionsAt([0, 0, 0, -1, 0, 0, -2, 0, 0], [0, -1, -2], [0, 1, 1, 2], 1, 0.5)[0]).toBeCloseTo(-1.5);
    expect(positionsAt([0, 0, 0, 0, 0, 0], [0, 0], [0, 1], 3, 0).length).toBe(0);
  });
});

describe("keyframe editing", () => {
  const base = emptyAnimation();
  const cam = (time: number, x: number) => ({ time, position: [x, 0, 5] as [number, number, number], target: [0, 0, 0] as [number, number, number], fov: 50 });

  it("adds camera keys snapped to frames, replaces a key at the same frame, keeps order", () => {
    let anim = addCameraKey(base, cam(1.004, 1));
    anim = addCameraKey(anim, cam(0, 0));
    anim = addCameraKey(anim, cam(1.01, 2));
    expect(anim.camera.map((k) => [k.time, k.position[0]])).toEqual([[0, 0], [1, 2]]);
    expect(removeCameraKey(anim, 0).camera).toHaveLength(1);
  });

  it("object and range keys create and remove tracks", () => {
    const box = { ...geometryObject("box", "b"), id: "b" } as SceneObject;
    let anim = addObjectKey(base, "b", objectKey(box, 0.5));
    anim = addRangeKey(anim, "b", { time: 0, min: 0, max: 1 });
    expect(anim.tracks).toHaveLength(1);
    expect(anim.tracks[0].transform[0]).toEqual({ time: 0.5, position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1], opacity: 1, visible: true });
    anim = removeObjectKey(anim, "b", 0.5);
    anim = removeRangeKey(anim, "b", 0);
    expect(anim.tracks).toEqual([]);
  });

  it("particles settings and last key time", () => {
    const anim = setParticles(addCameraKey(base, cam(3, 0)), "s", { object_id: "s", per_line: 5, time_scale: 1, size: 1 });
    expect(anim.particles).toHaveLength(1);
    expect(setParticles(anim, "s", null).particles).toEqual([]);
    expect(lastKeyTime(anim)).toBe(3);
    expect(lastKeyTime(base)).toBe(0);
  });

  it("step counts from series and CSV time steps", () => {
    const a = { ...geometryObject("box", "a"), id: "a", type: "dataset", shape: null, data: { dataset_id: 1, series_id: 9, time_index: 0 } } as unknown as SceneObject;
    const b = { ...a, id: "b", data: { dataset_id: 2, series_id: null, time_index: 0 } } as unknown as SceneObject;
    const c = { ...a, id: "c", data: { dataset_id: 3, series_id: null, time_index: 0 } } as unknown as SceneObject;
    const datasets = [
      { id: 2, display: { time_steps: { values: [0, 1, 2] } } },
      { id: 3, display: { time_steps: null } },
    ] as unknown as Dataset[];
    const series = [{ id: 9, dataset_ids: [1, 4, 5, 6] }] as unknown as Series[];
    expect(stepCounts({ ...emptyScene(), objects: [a, b, c] }, datasets, series)).toEqual({ a: 4, b: 3, c: 1 });
  });
});

describe("series objects switch files with the data step", () => {
  it("sets dataset_id from the series members", () => {
    const obj = { ...geometryObject("box", "s"), id: "s", type: "dataset", shape: null, data: { dataset_id: 10, series_id: 3, time_index: 0, range: { mode: "auto", min: null, max: null } } } as unknown as SceneObject;
    const scene = { ...emptyScene(), objects: [obj], animation: { ...emptyAnimation(), data_time: { enabled: true, steps_per_second: 1, start_step: 0, loop: false } } };
    const at = evaluateScene(scene, 2.5, { s: 3 }, { s: [10, 11, 12] });
    expect(at.objects[0].data).toMatchObject({ time_index: 2, dataset_id: 12 });
  });
});

describe("captions (same values as the server tests)", () => {
  const list = [
    { start: 1, end: 3, title: "A", subtitle: "", place: "lower_left" as const },
    { start: 2, end: 2.2, title: "short", subtitle: "", place: "lower_left" as const },
  ];
  it("fades in and out over 0.4 s, half the length when short", () => {
    expect(captionsAt(list, 0.99)).toEqual([]);
    expect(captionsAt(list, 1)[0].alpha).toBe(0);
    expect(captionsAt(list, 1.2)[0].alpha).toBeCloseTo(0.5);
    expect(captionsAt(list, 2)[0].alpha).toBe(1);
    expect(captionsAt(list, 3)).toEqual([]);
    expect(captionsAt(list, 2.1).find((c) => c.title === "short")!.alpha).toBeCloseTo(1);
  });
});

describe("grow (same values as the server tests)", () => {
  const track = { object_id: "ag", transform: [], color_range: [], grow: [{ time: 1, radius: 20 }, { time: 3, radius: 140 }] };
  it("interpolates the visible radius and holds the ends", () => {
    expect(growAt(track, 0, "linear")).toBe(20);
    expect(growAt(track, 2, "linear")).toBeCloseTo(80);
    expect(growAt(track, 9, "linear")).toBe(140);
    expect(growAt({ ...track, grow: [] }, 1, "linear")).toBeNull();
    expect(growAt(undefined, 1, "linear")).toBeNull();
  });
});

describe("spline camera (same values as the server tests)", () => {
  const keys = [0, 2, 4].map((time, i) => ({ time, position: [i * 10, 0, 0] as [number, number, number], target: [0, 0, 0] as [number, number, number], fov: 30 }));
  const anim = { ...emptyAnimation(), duration: 4, camera: keys, interpolation: "spline" as const };
  const x = (t: number) => cameraAt(anim, t, null)!.position[0];
  it("passes the keys and keeps moving through the middle key", () => {
    expect(x(2)).toBeCloseTo(10);
    expect((x(2.001) - x(1.999)) / 0.002).toBeCloseTo(5, 2);
    expect((x(0.002) - x(0)) / 0.002).toBeLessThan(1);
  });
});
