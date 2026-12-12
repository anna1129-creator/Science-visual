import { describe, expect, it } from "vitest";
import type { ComposedStructure, Scene } from "@/lib/api/types";
import { asComposed, withPart, withoutPart, withValue } from "./edit";
import { withShared } from "./share";

const structure = (show: string[] | null, film = 500, gold = 80) => ({
  model: "composed", handedness: "right", name: "cell", show, resolution: 96,
  values: [{ name: "film", value: film, basis: "stated_in_text" }, { name: "gold", value: gold, basis: "stated_in_text" }],
  parts: [{ id: "glass", label: "Glass" }, { id: "layer", label: "Layer" }, { id: "contact", label: "Contact" }],
}) as unknown as ComposedStructure;
const object = (id: string, chiral: ComposedStructure) => ({ id, shape: { kind: "chiral", chiral } });
const scene = { objects: [
  object("subject", structure(["glass"])), object("part_layer", structure(["layer"])),
  object("vary3_1", structure(null, 300)), object("vary3_2", structure(null, 500)),
  { id: "light", shape: null }, object("other", { ...structure(null), name: "another" }),
] } as unknown as Scene;
const at = (s: Scene, id: string) => asComposed(s.objects.find((o) => o.id === id)!.shape!.chiral)!;
const value = (s: Scene, id: string, name: string) => at(s, id).values.find((v) => v.name === name)!.value;

describe("구조를 나눠 가진 물체들", () => {
  it("값을 바꾸면 같은 구조의 물체가 함께 바뀌고, 보이는 부품은 그대로다", () => {
    const out = withShared(scene, "subject", withValue(at(scene, "subject"), "film", 900));
    expect([value(out, "subject", "film"), value(out, "part_layer", "film"), value(out, "other", "film")]).toEqual([900, 900, 500]);
    expect([at(out, "subject").show, at(out, "part_layer").show]).toEqual([["glass"], ["layer"]]);
  });

  it("비교용 물체는 비교하는 값을 지키고 다른 값만 따라 바뀐다", () => {
    const film = withShared(scene, "part_layer", withValue(at(scene, "part_layer"), "film", 900));
    expect([value(film, "vary3_1", "film"), value(film, "vary3_2", "film")]).toEqual([300, 500]);
    const gold = withShared(scene, "part_layer", withValue(at(scene, "part_layer"), "gold", 120));
    expect([value(gold, "vary3_1", "gold"), value(gold, "vary3_1", "film")]).toEqual([120, 300]);
    const one = withShared(scene, "vary3_1", withValue(at(scene, "vary3_1"), "film", 250));
    expect([value(one, "vary3_1", "film"), value(one, "subject", "film")]).toEqual([250, 500]);
  });

  it("부품 이름 · 지우기도 전하고, 남는 부품이 없는 물체는 그대로 둔다", () => {
    const named = withShared(scene, "subject", withPart(at(scene, "subject"), "layer", { label: "Absorber" }));
    expect(at(named, "part_layer").parts[1].label).toBe("Absorber");
    const removed = withShared(scene, "subject", withoutPart(at(scene, "subject"), "layer"));
    expect([at(removed, "subject").parts.length, at(removed, "part_layer").parts.length]).toEqual([2, 3]);
  });
});
