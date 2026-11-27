import { describe, expect, it } from "vitest";
import type { Animation, SceneObject } from "@/lib/api/types";
import { arcPoint, spinAnimation } from "./spin";

const anim = { duration: 5, fps: 24, interpolation: "smooth", camera: [], tracks: [], data_time: { enabled: false, steps_per_second: 1 }, particles: [] } as unknown as Animation;
const obj = { id: "h1", opacity: 1, visible: true, transform: { position: [1, 2, 3], rotation: [0, 10, 0], scale: [1, 1, 1] } } as unknown as SceneObject;

describe("spin", () => {
  it("clockwise around the model axis = negative degrees, constant speed, video length", () => {
    const out = spinAnimation(anim, obj, { axis: 1, clockwise: true, secondsPerTurn: 8, turns: 2 });
    const keys = out.tracks[0].transform;
    expect(keys.map((k) => k.time)).toEqual([0, 16]);
    expect(keys[0].rotation).toEqual([0, 10, 0]);
    expect(keys[1].rotation).toEqual([0, 10 - 720, 0]);
    expect(keys[1].position).toEqual([1, 2, 3]);
    expect(out.interpolation).toBe("linear");
    expect(out.duration).toBe(16);
  });

  it("counter-clockwise is positive and replaces old keys of that object only", () => {
    const withOld = { ...anim, tracks: [{ object_id: "h1", transform: [{ time: 3 } as never], color_range: [] }, { object_id: "other", transform: [], color_range: [] }] } as Animation;
    const out = spinAnimation(withOld, obj, { axis: 0, clockwise: false, secondsPerTurn: 4, turns: 1 });
    expect(out.tracks.find((t) => t.object_id === "h1")!.transform[1].rotation).toEqual([360, 10, 0]);
    expect(out.tracks.some((t) => t.object_id === "other")).toBe(true);
  });

  it("arc points go the positive way around each axis", () => {
    const y = arcPoint(1, 1, Math.PI / 2);
    expect(y[0]).toBeCloseTo(0);
    expect(y[2]).toBeCloseTo(-1); // +Y 회전: +X 에서 −Z 쪽으로(위에서 보면 반시계)
  });
});
