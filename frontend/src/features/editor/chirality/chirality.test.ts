import { describe, expect, it } from "vitest";
import type { Helix, Scene, Vec3 } from "@/lib/api/types";
import { emptyScene, geometryObject, groupObject, HELIX_DEFAULTS, lightObject } from "../state/defaults";
import { addObject, findObject, updateObject } from "../state/sceneOps";
import {
  apparentHandedness,
  helixOverlaps,
  helixPoint,
  helixPoints,
  measuredHandedness,
  mirrorCopy,
  mirrorObject,
  mirrorSign,
  objectWidth,
} from "./chirality";

const right: Helix = { ...HELIX_DEFAULTS };
const left: Helix = { ...HELIX_DEFAULTS, handedness: "left" };

/** 나선 하나(필요하면 그룹 안). */
function sceneWithHelix(helix: Helix = right, scale: Vec3 = [1, 1, 1], groupScale: Vec3 | null = null): Scene {
  let scene = emptyScene();
  let parent: string | null = null;
  if (groupScale) {
    scene = addObject(scene, { ...groupObject("g"), id: "g", transform: { position: [0, 0, 0], rotation: [0, 0, 0], scale: groupScale } });
    parent = "g";
  }
  const h = geometryObject("helix", "h");
  return addObject(scene, { ...h, id: "h", shape: { ...h.shape!, helix }, transform: { ...h.transform, scale } }, parent);
}

describe("helix geometry", () => {
  it("starts at angle 0 on +X and is centered in height", () => {
    const [x, y, z] = helixPoint(right, 0);
    expect(x).toBeCloseTo(0.5);
    expect(z).toBeCloseTo(0);
    expect(y).toBeCloseTo(-(3 * 0.4) / 2);
    expect(helixPoint(right, 2 * Math.PI * 3)[1]).toBeCloseTo((3 * 0.4) / 2);
  });

  it("rises one pitch per turn and keeps the radius", () => {
    const a = helixPoint(right, 1);
    const b = helixPoint(right, 1 + 2 * Math.PI);
    expect(b[1] - a[1]).toBeCloseTo(0.4);
    for (const [x, , z] of helixPoints(right, 50)) expect(Math.hypot(x, z)).toBeCloseTo(0.5);
  });

  it("right-handed: the first quarter turn goes from +X toward −Z (right-hand rule about +Y)", () => {
    const [x, , z] = helixPoint(right, Math.PI / 2);
    expect(x).toBeCloseTo(0);
    expect(z).toBeCloseTo(-0.5);
    expect(helixPoint(left, Math.PI / 2)[2]).toBeCloseTo(0.5);
  });

  it("measured handedness matches the setting", () => {
    expect(measuredHandedness(helixPoints(right, 200))).toBe("right");
    expect(measuredHandedness(helixPoints(left, 200))).toBe("left");
  });

  it("a reflection (one axis negated) turns a right-handed helix into a left-handed one", () => {
    for (const axis of [0, 1, 2]) {
      const mirrored = helixPoints(right, 200).map((p) => p.map((v, i) => (i === axis ? -v : v)) as Vec3);
      expect(measuredHandedness(mirrored)).toBe("left");
    }
  });

  it("a rotation keeps the handedness", () => {
    const c = Math.cos(1.1);
    const s = Math.sin(1.1);
    const rotated = helixPoints(right, 200).map(([x, y, z]) => [x * c - y * s, x * s + y * c, z] as Vec3);
    expect(measuredHandedness(rotated)).toBe("right");
  });

  it("flags overlapping tubes", () => {
    expect(helixOverlaps(right)).toEqual({ turns: false, axis: false });
    expect(helixOverlaps({ ...right, tube_radius: 0.25 })).toEqual({ turns: true, axis: false });
    expect(helixOverlaps({ ...right, tube_radius: 0.6, pitch: 2 })).toEqual({ turns: false, axis: true });
  });
});

describe("mirroring", () => {
  it("geometryObject('helix') has default helix settings", () => {
    expect(geometryObject("helix", "h").shape).toEqual({ kind: "helix", size: [1, 1, 1], helix: HELIX_DEFAULTS });
    expect(geometryObject("box", "b").shape?.helix).toBeUndefined();
  });

  it("mirrorSign multiplies reflections through parent groups", () => {
    expect(mirrorSign(sceneWithHelix(), "h")).toBe(1);
    expect(mirrorSign(sceneWithHelix(right, [-1, 1, 1]), "h")).toBe(-1);
    expect(mirrorSign(sceneWithHelix(right, [-1, -1, 1]), "h")).toBe(1);
    expect(mirrorSign(sceneWithHelix(right, [1, 1, 1], [1, 1, -2]), "h")).toBe(-1);
    expect(mirrorSign(sceneWithHelix(right, [-1, 1, 1], [1, 1, -2]), "h")).toBe(1);
  });

  it("apparent handedness accounts for reflections in the transform", () => {
    expect(apparentHandedness(sceneWithHelix(), findObject(sceneWithHelix(), "h")!)).toBe("right");
    const flipped = sceneWithHelix(right, [1, 1, 1], [-1, 1, 1]);
    expect(apparentHandedness(flipped, findObject(flipped, "h")!)).toBe("left");
  });

  it("mirroring a helix flips its handedness and keeps the scale positive", () => {
    const scene = mirrorObject(sceneWithHelix(), "h");
    const h = findObject(scene, "h")!;
    expect(h.shape?.helix?.handedness).toBe("left");
    expect(h.transform.scale).toEqual([1, 1, 1]);
    expect(findObject(mirrorObject(scene, "h"), "h")!.shape?.helix?.handedness).toBe("right");
  });

  it("mirroring another object negates its x scale", () => {
    const box = { ...geometryObject("box", "b"), id: "b" };
    const scene = mirrorObject(addObject(emptyScene(), box), "b");
    expect(findObject(scene, "b")!.transform.scale).toEqual([-1, 1, 1]);
    expect(mirrorSign(scene, "b")).toBe(-1);
  });

  it("mirror copy sits beside the original with the opposite handedness", () => {
    const scene = updateObject(sceneWithHelix(), "h", { transform: { position: [1, 2, 3], rotation: [0, 0, 0], scale: [2, 1, 1] } });
    const { scene: next, newId } = mirrorCopy(scene, "h", " (mirror)");
    const copy = findObject(next, newId)!;
    expect(copy.name).toBe("h (mirror)");
    expect(copy.shape?.helix?.handedness).toBe("left");
    expect(findObject(next, "h")!.shape?.helix?.handedness).toBe("right");
    const width = objectWidth(findObject(scene, "h")!)!;
    expect(width).toBeCloseTo(2 * (0.5 + 0.05) * 2);
    expect(copy.transform.position[0]).toBeCloseTo(1 + width * 1.5);
    expect(copy.transform.position.slice(1)).toEqual([2, 3]);
  });

  it("lights and missing objects are left alone", () => {
    const scene = addObject(sceneWithHelix(), { ...lightObject("directional", "sun"), id: "sun" });
    expect(mirrorObject(scene, "sun")).toBe(scene);
    expect(mirrorCopy(scene, "sun", " (mirror)").newId).toBeNull();
    expect(mirrorCopy(scene, "nope", " (mirror)").newId).toBeNull();
  });
});
