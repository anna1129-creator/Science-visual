import { describe, expect, it } from "vitest";
import type { ChiralField, ChiralPreset, ChiralStructure, Scene, SceneObject } from "@/lib/api/types";
import { apparentHand, mirrorCopy, mirrorObject, mirrorSign } from "../chirality";
import { chiralObject, emptyScene } from "../../state/defaults";
import { findObject } from "../../state/sceneOps";
import { buildKey, decodeFloat32, decodeUint32 } from "./build";
import { applyPreset, checkValue, chiralWidth, lookFor, materialAfterChange, rangeText, sliderRange, sourceState } from "./catalog";

const HELIX: ChiralStructure = { model: "particle_helix", handedness: "right", material: "Au", particle_diameter: 10, count: 9, turns: 1, helix_radius: 17, pitch: 57, scaffold_diameter: 16 };
const CPL: ChiralStructure = { model: "cpl_beam", helicity: "positive", wavelength: 520, periods: 3, amplitude: 60, phase: 0, arrows_per_wavelength: 16 };

function sceneWith(obj: SceneObject): Scene {
  return { ...emptyScene(), objects: [obj] };
}

const PRESET: ChiralPreset = {
  id: "kuzyk2012_au_helix",
  model: "particle_helix",
  reference: "Kuzyk et al., Nature 483, 311–314 (2012)",
  structure: HELIX,
  sources: { pitch: { kind: "preset", value: 57, label: "Kuzyk", page: 312, quote: "helical pitch 57 nm" } },
  unstated: ["turns"],
  notes: [],
};

describe("chiral structures: mirror", () => {
  it("mirror flips the hand field and keeps every other value", () => {
    const obj = chiralObject(HELIX, {}, lookFor(HELIX), "helix");
    const scene = mirrorObject(sceneWith(obj), obj.id);
    const after = findObject(scene, obj.id)!;
    expect(after.shape!.chiral!.handedness).toBe("left");
    expect({ ...after.shape!.chiral, handedness: "right" }).toEqual(HELIX);
    expect(after.transform.scale).toEqual([1, 1, 1]);
    expect(mirrorSign(scene, obj.id)).toBe(1);
  });

  it("light uses helicity, not left/right", () => {
    const obj = chiralObject(CPL, {}, lookFor(CPL), "light");
    const scene = mirrorObject(sceneWith(obj), obj.id);
    expect(findObject(scene, obj.id)!.shape!.chiral!.helicity).toBe("negative");
  });

  it("apparent hand follows reflections in the transform", () => {
    const obj = chiralObject(HELIX, {}, lookFor(HELIX), "helix");
    expect(apparentHand(sceneWith(obj), obj)).toEqual({ field: "handedness", value: "right" });
    const flipped = { ...obj, transform: { ...obj.transform, scale: [-1, 1, 1] as [number, number, number] } };
    expect(apparentHand(sceneWith(flipped), flipped)).toEqual({ field: "handedness", value: "left" });
  });

  it("mirror copy sits beside the original (width from the nm values)", () => {
    const obj = chiralObject(HELIX, {}, lookFor(HELIX), "helix");
    const { scene, newId } = mirrorCopy(sceneWith(obj), obj.id, " (mirror)");
    const copy = findObject(scene, newId!)!;
    expect(copy.shape!.chiral!.handedness).toBe("left");
    expect(copy.transform.position[0]).toBeCloseTo(chiralWidth(HELIX) * 1.5);
    expect(chiralWidth(HELIX)).toBe(44);
  });
});

describe("chiral structures: sources", () => {
  it("compares the value with what the source states", () => {
    expect(sourceState(57, undefined)).toBe("none");
    expect(sourceState(57, { kind: "preset", value: 57 })).toBe("match");
    expect(sourceState(57.0000000001, { kind: "preset", value: 57 })).toBe("match");
    expect(sourceState(60, { kind: "preset", value: 57 })).toBe("differs");
    expect(sourceState("left", { kind: "paper", value: "right" })).toBe("differs");
    expect(sourceState(3, { kind: "user", value: null })).toBe("match");
  });

  it("preset keeps quotes and marks unstated values", () => {
    const applied = applyPreset(PRESET);
    expect(applied.chiral).toEqual(HELIX);
    expect(applied.sources.pitch.page).toBe(312);
    expect(applied.sources.turns).toMatchObject({ kind: "unstated", value: 1, quote: null });
    expect(applied.chiral).not.toBe(PRESET.structure);
  });

  it("metal change recolours only an untouched material", () => {
    const silver = { ...HELIX, material: "Ag" };
    const obj = chiralObject(HELIX, {}, lookFor(HELIX), "helix");
    expect(materialAfterChange(obj, HELIX, silver)).toEqual(lookFor(silver));
    const painted = { ...obj, material: { ...obj.material, base_color: "#ff0000" } };
    expect(materialAfterChange(painted, HELIX, silver).base_color).toBe("#ff0000");
  });
});

describe("chiral structures: value checks", () => {
  const pitch: ChiralField = { name: "pitch", type: "number", default: 57, unit: "nm", exclusive_min: 0, max: 10000 };
  const count: ChiralField = { name: "count", type: "integer", default: 9, unit: null, min: 2, max: 200 };

  it("uses the server ranges", () => {
    expect(checkValue(pitch, 57)).toBeNull();
    expect(checkValue(pitch, 0)).toEqual({ key: "chiral.outOfRange", params: { range: "0 < x ≤ 10000" } });
    expect(checkValue(pitch, 10001)).not.toBeNull();
    expect(checkValue(count, 2.5)).toBe("chiral.mustBeInteger");
    expect(checkValue(count, 1)).not.toBeNull();
    expect(rangeText(count)).toBe("2 ≤ x ≤ 200");
  });

  it("slider stays near the useful values", () => {
    const range = sliderRange(pitch, 57);
    expect(range.min).toBe(0);
    expect(range.max).toBe(228);
    expect(sliderRange(count, 9).step).toBe(1);
  });
});

describe("chiral structures: transport", () => {
  it("cache key ignores field order", () => {
    const shuffled = Object.fromEntries(Object.entries(HELIX).reverse()) as ChiralStructure;
    expect(buildKey(shuffled)).toBe(buildKey(HELIX));
    expect(buildKey({ ...HELIX, pitch: 58 })).not.toBe(buildKey(HELIX));
  });

  it("decodes little-endian float32 and uint32", () => {
    const floats = new Float32Array([1.5, -2, 3.25]);
    const ints = new Uint32Array([0, 7, 4294967295]);
    const b64 = (buf: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(buf)));
    expect(Array.from(decodeFloat32(b64(floats.buffer)))).toEqual([1.5, -2, 3.25]);
    expect(Array.from(decodeUint32(b64(ints.buffer)))).toEqual([0, 7, 4294967295]);
  });
});
