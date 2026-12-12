import { describe, expect, it } from "vitest";
import type { ComposedStructure } from "@/lib/api/types";
import { canRemove, shapeText, usedBy, withoutPart, withShapeText, withShown, withValue } from "./edit";

const part = (id: string, shape: object) => ({ id, label: id, material: "", color: null, finish: null, opacity: 1, quote: "", page: null, verified: null, ...shape });
const base = {
  model: "composed", handedness: "right", name: "test", show: null, resolution: 96,
  values: [
    { name: "d", label: "Core", value: 20, unit: "nm", basis: "stated_in_text", page: 3, quote: "20 nm cores", note: "", verified: true },
    { name: "d2", label: "Other", value: 5, unit: "nm", basis: "assumed", page: null, quote: "", note: "", verified: null },
  ],
  parts: [
    part("core", { solid: { kind: "sphere", dims: { radius: "d / 2" }, position: [0, 0, 0], axis: [0, 1, 0], spin: 0, repeats: [] }, cuts: [], coat: null }),
    part("shell", { solid: null, coat: { of: "core", thickness: "d2" }, cuts: [] }),
  ],
} as unknown as ComposedStructure;

describe("조립 구조 고치기", () => {
  it("값을 바꾸면 근거가 '직접 정함'이 되고 문장은 남는다", () => {
    const v = withValue(base, "d", 30).values[0];
    expect([v.value, v.basis, v.quote]).toEqual([30, "user", "20 nm cores"]);
    expect(withValue(base, "d", 20).values[0].basis).toBe("stated_in_text");
  });

  it("보이는 부품: 모두 보이면 null, 마지막 하나는 숨기지 않는다", () => {
    const one = withShown(base, "shell", false);
    expect(one.show).toEqual(["core"]);
    expect(withShown(one, "core", false)).toBe(one);
    expect(withShown(one, "shell", true).show).toBeNull();
  });

  it("다른 부품이 씌우고 있는 부품은 지우지 않는다", () => {
    expect(canRemove(base, "core")).toBe(false);
    expect(withoutPart(base, "shell").parts.map((p) => p.id)).toEqual(["core"]);
  });

  it("모양 글은 기본값을 빼고, 다시 읽으면 모양 칸만 바뀐다", () => {
    expect(JSON.parse(shapeText(base.parts[0]))).toEqual({ solid: { kind: "sphere", dims: { radius: "d / 2" } } });
    const next = withShapeText(base.parts[0], '{"solid":{"kind":"box","dims":{"x":1,"y":1,"z":1}}}')!;
    expect(next.label).toBe("core");
    expect((next.solid as { kind: string }).kind).toBe("box");
    expect(next.cuts).toBeUndefined();
    expect(withShapeText(base.parts[0], "{")).toBeNull();
  });

  it("값을 쓰는 부품만 찾는다(비슷한 이름은 다른 값)", () => {
    expect(usedBy(base, base.values[0])).toEqual(["core"]);
    expect(usedBy(base, base.values[1])).toEqual(["shell"]);
  });
});
