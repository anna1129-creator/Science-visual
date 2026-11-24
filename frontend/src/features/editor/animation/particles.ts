/**
 * 유선 위 입자 위치. 서버 backend/app/render/particles.py 와 같은 규칙.
 * 점마다 VTK 가 적은 적분 시간 τ(IntegrationTime)를 따라 τ 가 커지는 쪽(흐름 방향)으로 움직인다.
 * 적분기가 남긴 점 사이는 τ 로 선형 보간한다.
 */

/** 선분 (a, b) → 이어진 점 번호 목록(VTK polyline 은 (i, i+1) 순서). */
export function chains(segments: ArrayLike<number>): number[][] {
  const out: number[][] = [];
  let current: number[] = [];
  for (let s = 0; s < segments.length; s += 2) {
    const a = segments[s];
    const b = segments[s + 1];
    if (current.length && current[current.length - 1] === a) current.push(b);
    else {
      if (current.length > 1) out.push(current);
      current = [a, b];
    }
  }
  if (current.length > 1) out.push(current);
  return out;
}

function interp(x: number, xs: number[], ys: number[]): number {
  if (x <= xs[0]) return ys[0];
  if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
  let lo = 0;
  let hi = xs.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] <= x) lo = mid;
    else hi = mid;
  }
  const span = xs[hi] - xs[lo];
  const f = span > 0 ? (x - xs[lo]) / span : 0;
  return ys[lo] + (ys[hi] - ys[lo]) * f;
}

/** 모든 입자의 위치(x · y · z 이어 붙임). travel = t · time_scale. */
export function positionsAt(points: ArrayLike<number>, tau: ArrayLike<number>, segments: ArrayLike<number>, perLine: number, travel: number): Float32Array {
  const found: number[] = [];
  for (const chain of chains(segments)) {
    const order = [...chain].sort((a, b) => tau[a] - tau[b]);
    const times = order.map((i) => tau[i]);
    const span = times[times.length - 1] - times[0];
    if (!Number.isFinite(span) || span <= 0) continue;
    const xs = order.map((i) => points[i * 3]);
    const ys = order.map((i) => points[i * 3 + 1]);
    const zs = order.map((i) => points[i * 3 + 2]);
    for (let k = 0; k < perLine; k += 1) {
      const raw = (travel + (k * span) / perLine) % span;
      const phase = times[0] + (raw < 0 ? raw + span : raw);
      found.push(interp(phase, times, xs), interp(phase, times, ys), interp(phase, times, zs));
    }
  }
  return new Float32Array(found);
}
