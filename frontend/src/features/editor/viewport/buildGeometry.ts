import { BufferAttribute, BufferGeometry } from "three";

/** 셀 값은 삼각형마다 한 색이어야 해서 꼭짓점을 삼각형별로 펼친다(점 값으로 보간하지 않음). */
export function expandCells(
  positions: Float32Array,
  triangles: Uint32Array,
  cellColors: Float32Array,
): { positions: Float32Array; colors: Float32Array } {
  const count = triangles.length / 3;
  const outPositions = new Float32Array(count * 9);
  const outColors = new Float32Array(count * 9);
  for (let t = 0; t < count; t += 1) {
    for (let k = 0; k < 3; k += 1) {
      const vertex = triangles[t * 3 + k];
      const at = (t * 3 + k) * 3;
      outPositions[at] = positions[vertex * 3];
      outPositions[at + 1] = positions[vertex * 3 + 1];
      outPositions[at + 2] = positions[vertex * 3 + 2];
      outColors[at] = cellColors[t * 3];
      outColors[at + 1] = cellColors[t * 3 + 1];
      outColors[at + 2] = cellColors[t * 3 + 2];
    }
  }
  return { positions: outPositions, colors: outColors };
}

/** 표시용 BufferGeometry. colors 가 셀 값이면 펼친다. */
export function buildGeometry(
  positions: Float32Array,
  triangles: Uint32Array | null,
  colors: Float32Array | null,
  association: "point" | "cell" | null,
): BufferGeometry {
  const geometry = new BufferGeometry();
  if (triangles && colors && association === "cell") {
    const expanded = expandCells(positions, triangles, colors);
    geometry.setAttribute("position", new BufferAttribute(expanded.positions, 3));
    geometry.setAttribute("color", new BufferAttribute(expanded.colors, 3));
  } else {
    geometry.setAttribute("position", new BufferAttribute(positions, 3));
    if (colors) geometry.setAttribute("color", new BufferAttribute(colors, 3));
    if (triangles) geometry.setIndex(new BufferAttribute(triangles, 1));
  }
  if (triangles) geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  return geometry;
}
