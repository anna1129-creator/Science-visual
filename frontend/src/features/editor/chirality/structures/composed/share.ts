import type { ComposedStructure, Scene, SceneObject } from "@/lib/api/types";
import { asComposed, asStructure } from "./edit";

/** 비교용으로 나란히 놓은 물체(값 · 크기 · 조건 비교). 서버의 줄거리 → 장면이 이 이름으로 만든다. */
const COMPARED = /^((vary|size|var)\d+)_\d+$/;

const partIds = (s: ComposedStructure) => s.parts.map((p) => p.id).join("|");
const composedOf = (o: SceneObject) => asComposed(o.shape?.chiral);

/**
 * 영상 장면에서는 구조 하나가 부품마다 물체로 나뉘어 있다. 하나를 고치면 같은 구조를 나눠 가진 물체들도 함께 바꾼다(보이는 부품은 각자 그대로).
 * 비교용 물체에는 값만 전하고, 서로 다르게 놓은 바로 그 값은 건드리지 않는다. 비교용 물체 자체를 고치면 그것만 바뀐다.
 */
export function withShared(scene: Scene, id: string, next: ComposedStructure): Scene {
  const before = composedOf(scene.objects.find((o) => o.id === id) ?? ({} as SceneObject));
  const put = (o: SceneObject, structure: ComposedStructure): SceneObject => ({ ...o, shape: { ...o.shape!, chiral: asStructure(structure) } });
  const left = new Set(next.parts.map((p) => p.id));
  const same = (o: SceneObject) => {
    const s = composedOf(o);
    return s && before && s.name === before.name && partIds(s) === partIds(before);
  };
  const shares = before && !COMPARED.test(id) && next.parts.every((p) => before.parts.some((b) => b.id === p.id));

  /** 비교 묶음 안에서 서로 다른 값의 이름. */
  const compared = (group: string) => {
    const all = scene.objects.filter((o) => COMPARED.exec(o.id)?.[1] === group && same(o)).map((o) => composedOf(o)!);
    return new Set(next.values.map((v) => v.name).filter((name) => new Set(all.map((s) => s.values.find((v) => v.name === name)?.value)).size > 1));
  };

  return {
    ...scene,
    objects: scene.objects.map((o) => {
      if (o.id === id) return put(o, next);
      if (!shares || !same(o)) return o;
      const mine = composedOf(o)!;
      const group = COMPARED.exec(o.id)?.[1];
      if (group) {
        if (next.parts.length !== mine.parts.length) return o;
        const own = compared(group);
        return put(o, { ...mine, values: next.values.map((v) => (own.has(v.name) ? mine.values.find((m) => m.name === v.name)! : v)) });
      }
      const show = mine.show?.filter((i) => left.has(i)) ?? null;
      return show && !show.length ? o : put(o, { ...next, show });
    }),
  };
}
