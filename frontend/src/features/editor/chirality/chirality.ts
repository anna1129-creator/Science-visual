import type { Handedness, Helix, Scene, SceneObject, Vec3 } from "@/lib/api/types";
import { duplicateObject, findObject, updateObject } from "../state/sceneOps";
import { chiralWidth, HAND_FIELDS } from "./structures/catalog";

/**
 * 나선 위 한 점. t 는 0 ~ 2π·turns, 축은 +Y, 높이 가운데가 원점.
 * 오른손: (r cos t, p·t/2π − h/2, −r sin t). 왼손은 z 부호가 반대(서버 scene.Helix 설명과 같다).
 */
export function helixPoint(h: Helix, t: number): Vec3 {
  const height = h.turns * h.pitch;
  const y = (h.pitch * t) / (2 * Math.PI) - height / 2;
  const z = (h.handedness === "right" ? -1 : 1) * h.radius * Math.sin(t);
  return [h.radius * Math.cos(t), y, z];
}

/** 나선을 따라 segments + 1 개 점. */
export function helixPoints(h: Helix, segments: number): Vec3[] {
  const end = 2 * Math.PI * h.turns;
  return Array.from({ length: segments + 1 }, (_, i) => helixPoint(h, (end * i) / segments));
}

/**
 * 점들이 실제로 어느 쪽으로 감기는지 잰다(그린 모양을 거꾸로 확인하는 용도).
 * Y 축 둘레 각운동량 Σ(z·dx − x·dz)의 부호와 오르는 방향 Σdy 의 부호가 같으면 오른손.
 */
export function measuredHandedness(points: Vec3[]): Handedness | null {
  let turn = 0;
  let rise = 0;
  for (let i = 1; i < points.length; i += 1) {
    const [x, y, z] = points[i - 1];
    const [nx, ny, nz] = points[i];
    turn += z * (nx - x) - x * (nz - z);
    rise += ny - y;
  }
  if (turn === 0 || rise === 0) return null;
  return Math.sign(turn) === Math.sign(rise) ? "right" : "left";
}

/** 크기 세 성분 부호의 곱. 음수면 그 변환은 거울 반사를 품는다. */
function scaleSign(obj: SceneObject): 1 | -1 {
  const [x, y, z] = obj.transform.scale;
  return x * y * z < 0 ? -1 : 1;
}

/** 물체와 그 위 그룹들의 변환을 합쳤을 때 반사가 있는지(+1 없음, −1 있음). 회전은 부호를 바꾸지 않는다. */
export function mirrorSign(scene: Scene, id: string): 1 | -1 {
  let sign: 1 | -1 = 1;
  let current = findObject(scene, id);
  const seen = new Set<string>();
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    if (scaleSign(current) < 0) sign = sign === 1 ? -1 : 1;
    current = current.parent_id ? findObject(scene, current.parent_id) : undefined;
  }
  return sign;
}

/** 나선이 화면에 보이는 감긴 방향(설정 방향을 변환의 반사로 뒤집은 것). 나선이 아니면 null. */
export function apparentHandedness(scene: Scene, obj: SceneObject): Handedness | null {
  const helix = obj.shape?.kind === "helix" ? obj.shape.helix : null;
  if (!helix) return null;
  if (mirrorSign(scene, obj.id) > 0) return helix.handedness;
  return helix.handedness === "right" ? "left" : "right";
}

/** 카이랄 구조의 보이는 손잡이 값(설정 값을 변환의 반사로 뒤집은 것). 카이랄 구조가 아니면 null. */
export function apparentHand(scene: Scene, obj: SceneObject): { field: string; value: string } | null {
  const chiral = obj.shape?.kind === "chiral" ? obj.shape.chiral : null;
  if (!chiral) return null;
  const { field, values } = HAND_FIELDS[chiral.model];
  const set = String(chiral[field]);
  if (mirrorSign(scene, obj.id) > 0) return { field, value: set };
  return { field, value: set === values[0] ? values[1] : values[0] };
}

/** 거울상으로 바꾸기. 나선 · 카이랄 구조는 손잡이 값을 바꾸고(크기는 그대로), 다른 물체는 x 크기의 부호를 바꾼다. */
export function mirrorObject(scene: Scene, id: string): Scene {
  const obj = findObject(scene, id);
  if (!obj || obj.type === "light") return scene;
  if (obj.shape?.kind === "chiral" && obj.shape.chiral) {
    const chiral = obj.shape.chiral;
    const { field, values } = HAND_FIELDS[chiral.model];
    const next = chiral[field] === values[0] ? values[1] : values[0];
    return updateObject(scene, id, { shape: { ...obj.shape, chiral: { ...chiral, [field]: next } } });
  }
  if (obj.shape?.kind === "helix" && obj.shape.helix) {
    const helix = obj.shape.helix;
    return updateObject(scene, id, { shape: { ...obj.shape, helix: { ...helix, handedness: helix.handedness === "right" ? "left" : "right" } } });
  }
  const [x, y, z] = obj.transform.scale;
  return updateObject(scene, id, { transform: { ...obj.transform, scale: [-x, y, z] } });
}

/** 도형의 x 폭(변환 크기 포함). 도형이 아니면 모른다(null). */
export function objectWidth(obj: SceneObject): number | null {
  if (obj.type !== "geometry" || !obj.shape) return null;
  const local =
    obj.shape.kind === "chiral" && obj.shape.chiral
      ? chiralWidth(obj.shape.chiral)
      : obj.shape.kind === "helix" && obj.shape.helix
        ? 2 * (obj.shape.helix.radius + obj.shape.helix.tube_radius)
        : obj.shape.size[0];
  return local * Math.abs(obj.transform.scale[0]);
}

/** 거울상 복제: 복제한 뒤 거울상으로 바꾸고, 폭을 알면 +X 쪽으로 폭의 1.5배만큼 옮긴다(나란히 비교용). */
export function mirrorCopy(scene: Scene, id: string, suffix: string): { scene: Scene; newId: string | null } {
  const source = findObject(scene, id);
  if (!source || source.type === "light") return { scene, newId: null };
  const copied = duplicateObject(scene, id, suffix);
  if (!copied.newId) return copied;
  let next = mirrorObject(copied.scene, copied.newId);
  const width = objectWidth(source);
  if (width) {
    const copy = findObject(next, copied.newId)!;
    const [px, py, pz] = copy.transform.position;
    next = updateObject(next, copy.id, { transform: { ...copy.transform, position: [px + width * 1.5, py, pz] } });
  }
  return { scene: next, newId: copied.newId };
}

/** 관이 이웃 바퀴나 축과 겹치는지(그리기는 하지만 알려 준다). */
export function helixOverlaps(h: Helix): { turns: boolean; axis: boolean } {
  return { turns: 2 * h.tube_radius >= h.pitch, axis: h.tube_radius >= h.radius };
}
