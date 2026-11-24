import type { Dataset, SceneObject, Vec3 } from "@/lib/api/types";

/** 원소 기호(원자 번호 → 기호). 없는 번호는 "Z{n}". */
const SYMBOLS = [
  "", "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
  "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
  "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
];

/** 원소 색(Jmol 의 CPK 색). 표에 없는 원소는 분홍(#FF1493, Jmol 기본). */
const COLORS: Record<number, string> = {
  1: "#FFFFFF", 2: "#D9FFFF", 3: "#CC80FF", 4: "#C2FF00", 5: "#FFB5B5", 6: "#909090", 7: "#3050F8", 8: "#FF0D0D",
  9: "#90E050", 10: "#B3E3F5", 11: "#AB5CF2", 12: "#8AFF00", 13: "#BFA6A6", 14: "#F0C8A0", 15: "#FF8000", 16: "#FFFF30",
  17: "#1FF01F", 18: "#80D1E3", 19: "#8F40D4", 20: "#3DFF00", 25: "#9C7AC7", 26: "#E06633", 27: "#F090A0", 28: "#50D050",
  29: "#C88033", 30: "#7D80B0", 34: "#FFA100", 35: "#A62929", 53: "#940094",
};
export const UNKNOWN_COLOR = "#FF1493";

export function elementSymbol(z: number): string {
  return SYMBOLS[z] ?? `Z${z}`;
}

export function elementColor(z: number): string {
  return COLORS[z] ?? UNKNOWN_COLOR;
}

/** 공-막대 모형의 공 크기(Å). 보기용 크기이고 실제 원자 반지름이 아니다. */
export function ballRadius(z: number): number {
  if (z === 1) return 0.2;
  if (z <= 10) return 0.3;
  return 0.38;
}

export const BOND_RADIUS = 0.08;

/** 거울상으로 보이면 R ↔ S. 가짜 비대칭(r · s)과 정해지지 않은 것(?)은 반사해도 그대로. */
export function apparentLabel(label: string, mirrored: boolean): string {
  if (!mirrored) return label;
  if (label === "R") return "S";
  if (label === "S") return "R";
  return label;
}

export interface BondStick {
  start: Vec3;
  end: Vec3;
  radius: number;
}

function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function unit(a: Vec3): Vec3 {
  const n = Math.hypot(...a);
  return n === 0 ? [0, 0, 0] : [a[0] / n, a[1] / n, a[2] / n];
}

/** 결합과 수직인 방향(이중 · 삼중 결합 막대를 나란히 놓을 쪽). */
function sideways(dir: Vec3): Vec3 {
  const helper: Vec3 = Math.abs(dir[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
  return unit(cross(dir, helper));
}

/**
 * 결합마다 막대. 단일 1개, 이중 2개, 삼중 3개를 나란히. 방향족(1.5)은 굵은 막대 1개 + 가는 막대 1개.
 * positions 는 원자마다 x · y · z, bonds 는 원자 번호 두 개씩.
 */
export function bondSticks(positions: ArrayLike<number>, bonds: ArrayLike<number>, orders: ArrayLike<number>): BondStick[] {
  const at = (i: number): Vec3 => [positions[i * 3], positions[i * 3 + 1], positions[i * 3 + 2]];
  const sticks: BondStick[] = [];
  for (let b = 0; b < orders.length; b += 1) {
    const start = at(bonds[b * 2]);
    const end = at(bonds[b * 2 + 1]);
    const order = orders[b];
    const count = order >= 2.5 ? 3 : order >= 1.25 ? 2 : 1;
    if (count === 1) {
      sticks.push({ start, end, radius: BOND_RADIUS });
      continue;
    }
    const side = sideways(unit(sub(end, start)));
    const gap = BOND_RADIUS * 2.2;
    const shifts = count === 2 ? [-gap / 2, gap / 2] : [-gap, 0, gap];
    shifts.forEach((shift, i) => {
      const move = (p: Vec3): Vec3 => [p[0] + side[0] * shift, p[1] + side[1] * shift, p[2] + side[2] * shift];
      const thin = order > 1.25 && order < 1.75 && i === 1;
      sticks.push({ start: move(start), end: move(end), radius: (count === 2 ? 0.6 : 0.5) * BOND_RADIUS * (thin ? 0.6 : 1) });
    });
  }
  return sticks;
}

/**
 * 거울상 파일 물체를 놓을 자리: 원래 분자 오른쪽(+X)에 폭의 1.5배(최소 2 Å) 떨어져.
 * 거울상 파일은 x 가 뒤집혀 있어 중심이 −cx 이므로, 물체 위치에 2·cx 를 더해 맞춘다.
 */
export function besideMirror(object: SceneObject, dataset: Dataset): Vec3 | null {
  const b = dataset.display?.bounds;
  if (!b) return null;
  const cx = (b[0] + b[1]) / 2;
  const gap = Math.max(2, (b[1] - b[0]) * 1.5);
  const [x, y, z] = object.transform.position;
  return [x + 2 * cx + gap, y, z];
}
