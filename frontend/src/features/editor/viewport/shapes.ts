import { Matrix4, Quaternion, Vector3 } from "three";
import type { Vec3 } from "@/lib/api/types";

const UP = new Vector3(0, 1, 0);

/** 화살표 변환 행렬. 길이는 |v| / 최대 크기 × 기준 길이. 0 벡터는 크기 0(안 보임). */
export function glyphMatrices(
  positions: Float32Array,
  vectors: Float32Array,
  maxMagnitude: number,
  baseLength: number,
): { matrices: Float32Array; hidden: number } {
  const count = positions.length / 3;
  const matrices = new Float32Array(count * 16);
  const matrix = new Matrix4();
  const rotation = new Quaternion();
  const direction = new Vector3();
  const position = new Vector3();
  const scale = new Vector3();
  let hidden = 0;
  for (let i = 0; i < count; i += 1) {
    direction.set(vectors[i * 3], vectors[i * 3 + 1], vectors[i * 3 + 2]);
    const magnitude = direction.length();
    position.set(positions[i * 3], positions[i * 3 + 1], positions[i * 3 + 2]);
    if (!(magnitude > 0) || !(maxMagnitude > 0)) {
      hidden += 1;
      scale.set(0, 0, 0);
      rotation.identity();
    } else {
      const length = (magnitude / maxMagnitude) * baseLength;
      rotation.setFromUnitVectors(UP, direction.divideScalar(magnitude));
      scale.set(length, length, length);
    }
    matrix.compose(position, rotation, scale);
    matrix.toArray(matrices, i * 16);
  }
  return { matrices, hidden };
}

/** 선분 번호 → 선분마다 두 점 좌표(그리고 색). */
export function segmentArrays(
  positions: Float32Array,
  segments: Uint32Array,
  colors: Float32Array | null,
): { positions: Float32Array; colors: Float32Array | null } {
  const count = segments.length / 2;
  const outPositions = new Float32Array(count * 6);
  const outColors = colors ? new Float32Array(count * 6) : null;
  for (let s = 0; s < count; s += 1) {
    for (let end = 0; end < 2; end += 1) {
      const point = segments[s * 2 + end];
      for (let axis = 0; axis < 3; axis += 1) {
        outPositions[s * 6 + end * 3 + axis] = positions[point * 3 + axis];
        if (outColors && colors) outColors[s * 6 + end * 3 + axis] = colors[point * 3 + axis];
      }
    }
  }
  return { positions: outPositions, colors: outColors };
}

/** 볼륨 격자가 차지하는 상자(점 값이면 첫 점 ~ 마지막 점). */
export function volumeBox(dimensions: Vec3, spacing: Vec3, origin: Vec3): { center: Vec3; size: Vec3 } {
  const size = dimensions.map((d, i) => Math.max((d - 1) * spacing[i], 1e-9)) as Vec3;
  const center = origin.map((o, i) => o + size[i] / 2) as Vec3;
  return { center, size };
}

/** 화살표 기준 길이: 범위 대각선의 1/20. */
export function glyphBaseLength(bounds: number[] | null, scale: number): number {
  if (!bounds) return scale;
  const diagonal = Math.hypot(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4]) || 1;
  return (diagonal / 20) * scale;
}
