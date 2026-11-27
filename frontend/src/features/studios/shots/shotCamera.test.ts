import { describe, expect, it } from "vitest";
import type { Animation, SceneObject } from "@/lib/api/types";
import { applyShots, newShot, shotKeys, shotsFromCaptions, type ShotPlan } from "./shotCamera";

const anim = { duration: 10, fps: 24, interpolation: "smooth", camera: [], tracks: [], data_time: { enabled: false, steps_per_second: 1, start_step: 0, loop: false }, particles: [] } as unknown as Animation;
const scene = { objects: [] as SceneObject[], view: { grid: false, axes: false, up_axis: "y", background: "#000" }, camera: null } as never;
const whole = { center: [0, 0, 0] as [number, number, number], radius: 10 };

describe("shot camera", () => {
  it("zoom in starts far and ends close", () => {
    const keys = shotKeys("scale_zoom_in", 0, 5, whole, "y", 0, 40, true);
    const dist = (k: (typeof keys)[number]) => Math.hypot(...k.position);
    expect(dist(keys[0])).toBeCloseTo(600, 0);
    expect(dist(keys[keys.length - 1])).toBeCloseTo(18, 0);
    expect(keys.map((k) => k.time)).toEqual([0, 2.75, 5]);
  });

  it("shots become camera keys, captions, cuts and duration without duplicate times", () => {
    const shots: ShotPlan[] = [
      { ...newShot(null, "Intro", 0), duration: 4, move: "scale_zoom_in" },
      { ...newShot(null, "", 1), duration: 6, move: "orbit_left" },
      { ...newShot(null, "End", 2), duration: 3, move: "pull_back_reveal", caption: false },
    ];
    const out = applyShots(anim, shots, scene, whole);
    expect(out.duration).toBe(13);
    expect(out.cuts).toEqual([4, 10]);
    expect(out.captions).toEqual([{ start: 0, end: 4, title: "Intro", subtitle: "", place: "lower_left", visible: true }]);
    const times = out.camera.map((k) => k.time);
    expect(new Set(times).size).toBe(times.length);
    expect(times.every((t, i) => i === 0 || t > times[i - 1])).toBe(true);
  });

  it("storyboard captions become shots", () => {
    const withCaps = { ...anim, captions: [{ start: 0, end: 3, title: "A", subtitle: "a", place: "lower_left" }, { start: 3, end: 8, title: "B", subtitle: "", place: "lower_left" }] } as Animation;
    const shots = shotsFromCaptions(withCaps, []);
    expect(shots.map((s) => [s.title, s.duration])).toEqual([["A", 3], ["B", 5]]);
    expect(shots[0].move).not.toBe(shots[1].move);
  });

  it("manual shot moves from the saved start view to the saved end view", () => {
    const start = { position: [0, 0, 10] as [number, number, number], target: [0, 0, 0] as [number, number, number], fov: 35 };
    const end = { position: [10, 0, 0] as [number, number, number], target: [0, 0, 0] as [number, number, number], fov: 50 };
    const shots: ShotPlan[] = [{ ...newShot(null, "Mine", 0), move: "manual", duration: 4, start_view: start, end_view: end }, { ...newShot(null, "Next", 1), duration: 2 }];
    const out = applyShots(anim, shots, scene, whole);
    expect(out.camera[0]).toEqual({ time: 0, ...start });
    expect(out.camera[1]).toMatchObject({ time: 3.98, position: [10, 0, 0], fov: 50 });
  });
});
