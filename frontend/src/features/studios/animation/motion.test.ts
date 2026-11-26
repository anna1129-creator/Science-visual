import { describe, expect, it } from "vitest";
import type { Animation } from "@/lib/api/types";
import { centerDistance, rescaleAnimation } from "./motion";

const base: Animation = {
  duration: 10, fps: 30, interpolation: "smooth",
  camera: [{ time: 0, position: [0, 0, 5], target: [0, 0, 0], fov: 40 } as never, { time: 10, position: [5, 0, 0], target: [0, 0, 0], fov: 40 } as never],
  tracks: [{ object_id: "a", transform: [{ time: 4 } as never], color_range: [], grow: [{ time: 6 } as never] }],
  data_time: { enabled: true, steps_per_second: 2 } as never,
  particles: [],
  captions: [{ start: 1, end: 3, title: "t", subtitle: "", place: "lower_left" }],
  cuts: [5],
};

describe("motion speed", () => {
  it("stretches every time by the same factor and keeps data in step", () => {
    const slow = rescaleAnimation(base, 2);
    expect(slow.duration).toBe(20);
    expect(slow.camera.map((k) => k.time)).toEqual([0, 20]);
    expect(slow.tracks[0].transform[0].time).toBe(8);
    expect(slow.tracks[0].grow![0].time).toBe(12);
    expect(slow.captions![0]).toMatchObject({ start: 2, end: 6 });
    expect(slow.cuts).toEqual([10]);
    expect(slow.data_time.steps_per_second).toBe(1);
  });

  it("ignores a bad factor and measures distance", () => {
    expect(rescaleAnimation(base, 0)).toBe(base);
    expect(centerDistance([0, 0, 0], [3, 4, 0])).toBe(5);
  });
});
