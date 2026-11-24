import { Box3, type BufferGeometry, type Object3D } from "three";

/** 보이는 메시 · 점 · 경계 상자만 합친 범위. 선택 상자 · 조명 표시는 뺀다. */
export function visibleBounds(root: Object3D): number[] | null {
  const box = new Box3();
  const part = new Box3();
  root.updateWorldMatrix(true, true);
  root.traverseVisible((node) => {
    if (node.userData.helper) return;
    const kind = node as unknown as { isMesh?: boolean; isPoints?: boolean; type: string; geometry?: BufferGeometry };
    if (!(kind.isMesh || kind.isPoints || kind.type === "Box3Helper") || !kind.geometry) return;
    if (!kind.geometry.boundingBox) kind.geometry.computeBoundingBox();
    if (!kind.geometry.boundingBox) return;
    part.copy(kind.geometry.boundingBox).applyMatrix4(node.matrixWorld);
    box.union(part);
  });
  if (box.isEmpty()) return null;
  return [box.min.x, box.max.x, box.min.y, box.max.y, box.min.z, box.max.z];
}

/** 두 범위가 거의 같은지(갱신을 줄이려고). */
export function sameBounds(a: number[] | null, b: number[] | null): boolean {
  if (a === null || b === null) return a === b;
  return a.every((v, i) => Math.abs(v - b[i]) <= 1e-9 * Math.max(1, Math.abs(v)));
}
