import { describe, expect, it } from "vitest";
import type { Dataset, SceneObject } from "@/lib/api/types";
import { apparentLabel, ballRadius, besideMirror, BOND_RADIUS, bondSticks, elementColor, elementSymbol, UNKNOWN_COLOR } from "./molecule";

describe("elements", () => {
  it("symbols and CPK colors", () => {
    expect([1, 6, 7, 8, 16].map(elementSymbol)).toEqual(["H", "C", "N", "O", "S"]);
    expect(elementSymbol(120)).toBe("Z120");
    expect(elementColor(8)).toBe("#FF0D0D");
    expect(elementColor(118)).toBe(UNKNOWN_COLOR);
  });

  it("hydrogen is drawn smaller", () => {
    expect(ballRadius(1)).toBeLessThan(ballRadius(6));
  });
});

describe("apparent R/S under a reflection", () => {
  it("swaps R and S only when mirrored", () => {
    expect(apparentLabel("R", false)).toBe("R");
    expect(apparentLabel("R", true)).toBe("S");
    expect(apparentLabel("S", true)).toBe("R");
  });

  it("keeps pseudoasymmetric and unknown labels", () => {
    expect(["r", "s", "?"].map((l) => apparentLabel(l, true))).toEqual(["r", "s", "?"]);
  });
});

describe("bond sticks", () => {
  const positions = [0, 0, 0, 1.5, 0, 0];

  it("single bond is one stick between the atoms", () => {
    expect(bondSticks(positions, [0, 1], [1])).toEqual([{ start: [0, 0, 0], end: [1.5, 0, 0], radius: BOND_RADIUS }]);
  });

  it("double and triple bonds are parallel sticks, symmetric about the bond axis", () => {
    for (const [order, count] of [[2, 2], [3, 3]] as const) {
      const sticks = bondSticks(positions, [0, 1], [order]);
      expect(sticks).toHaveLength(count);
      const meanOffset = sticks.reduce((sum, s) => sum + s.start[1] + s.start[2], 0);
      expect(meanOffset).toBeCloseTo(0);
      for (const s of sticks) {
        expect(s.end[0] - s.start[0]).toBeCloseTo(1.5);
        expect(s.start[1]).toBeCloseTo(s.end[1]);
        expect(s.start[2]).toBeCloseTo(s.end[2]);
      }
    }
  });

  it("aromatic bond has one thinner stick", () => {
    const [a, b] = bondSticks(positions, [0, 1], [1.5]);
    expect(b.radius).toBeLessThan(a.radius);
  });

  it("works for a bond along z", () => {
    const sticks = bondSticks([0, 0, 0, 0, 0, 1], [0, 1], [2]);
    expect(sticks).toHaveLength(2);
    expect(Math.hypot(sticks[0].start[0] - sticks[1].start[0], sticks[0].start[1] - sticks[1].start[1])).toBeGreaterThan(0);
  });
});

describe("placing the mirror-image molecule", () => {
  it("puts the mirrored file (centered at −cx) to the right of the original", () => {
    const dataset = { display: { bounds: [1, 3, 0, 1, 0, 1] } } as unknown as Dataset;
    const object = { transform: { position: [10, 2, 3] } } as unknown as SceneObject;
    const [x, y, z] = besideMirror(object, dataset)!;
    const originalCenter = 10 + 2;
    const mirrorCenter = x - 2;
    expect(mirrorCenter - originalCenter).toBeCloseTo(3);
    expect([y, z]).toEqual([2, 3]);
  });

  it("keeps at least 2 Å between small molecules and needs bounds", () => {
    const tiny = { display: { bounds: [0, 0.1, 0, 0, 0, 0] } } as unknown as Dataset;
    const object = { transform: { position: [0, 0, 0] } } as unknown as SceneObject;
    expect(besideMirror(object, tiny)![0] - 0.1).toBeCloseTo(2);
    expect(besideMirror(object, { display: null } as unknown as Dataset)).toBeNull();
  });
});
