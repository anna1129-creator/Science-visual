"""되풀이 → 강체 변환 목록. 변환은 (회전 3×3, 이동 3). 자리(position · axis · spin) 다음에 되풀이를 적힌 순서대로 겹친다."""

from functools import lru_cache
from itertools import permutations, product

import numpy as np

from app.composed import expr
from app.composed.schema import Repeat, Solid

Transform = tuple[np.ndarray, np.ndarray]
MAX_COPIES = 20_000


class TooMany(ValueError):
    def __init__(self, count: int):
        super().__init__(f"{count} copies")
        self.count = count


def about_y(deg: float) -> np.ndarray:
    """+Y 둘레 오른손 회전."""
    a = np.radians(deg)
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


def to_axis(direction) -> np.ndarray:
    """+Y 를 direction 으로 보내는 회전(가장 짧게)."""
    d = np.asarray(direction, np.float64)
    length = np.linalg.norm(d)
    if length < 1e-12:
        raise expr.ExprError("axis", "axis_zero")
    d = d / length
    v = np.array([d[2], 0.0, -d[0]])  # y × d
    c = d[1]
    if c < -1 + 1e-12:
        return np.diag([1.0, -1.0, -1.0])
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


@lru_cache(maxsize=1)
def cubic() -> tuple[np.ndarray, ...]:
    """정육면체의 돌리기 24 가지(거울 없음)."""
    out = []
    for perm in permutations(range(3)):
        for signs in product((1, -1), repeat=3):
            m = np.zeros((3, 3))
            for row, col in enumerate(perm):
                m[row, col] = signs[row]
            if np.linalg.det(m) > 0:
                out.append(m)
    return tuple(out)


def group(name: str) -> list[np.ndarray]:
    if name == "cubic":
        return list(cubic())
    if name == "tetrahedral":  # 짝수 자리바꿈 + 부호 곱이 + 인 12 가지
        return [m for m in cubic() if round(float(np.prod(m.sum(axis=1)))) == 1 and round(float(np.linalg.det(np.abs(m)))) == 1]
    n = {"twofold": 2, "threefold": 3, "fourfold": 4, "sixfold": 6}[name]
    return [about_y(360 * k / n) for k in range(n)]


def _count(dims: dict, name: str, scope: dict, default: float | None = None) -> int:
    value = expr.number(dims.get(name, default), scope)
    n = int(round(value))
    if n < 1:
        raise expr.ExprError(str(dims.get(name)), "count_below_one", name)
    if n > MAX_COPIES:
        raise TooMany(n)
    return n


def sphere_points(n: int) -> np.ndarray:
    """공 겉에 고르게 놓은 점(피보나치)."""
    k = np.arange(n) + 0.5
    y = 1 - 2 * k / n
    r = np.sqrt(np.maximum(0, 1 - y * y))
    a = np.pi * (1 + 5 ** 0.5) * k
    return np.column_stack([r * np.cos(a), y, r * np.sin(a)])


def _scatter(n: int, size: np.ndarray, gap: float, seed: int) -> np.ndarray:
    """상자 안 무작위 자리(같은 seed 는 늘 같은 결과). 가운데끼리 gap 이상 떨어지게, 자리가 없으면 놓을 수 있는 만큼만."""
    rng = np.random.default_rng(seed)
    placed = np.empty((0, 3))
    for _ in range(60):
        for p in (rng.random((max(64, n), 3)) - 0.5) * size:
            if len(placed) >= n:
                return placed
            if gap <= 0 or not len(placed) or np.min(np.linalg.norm(placed - p, axis=1)) >= gap:
                placed = np.vstack([placed, p])
    return placed


def transforms(r: Repeat, scope: dict) -> list[Transform]:
    d = r.dims
    num = lambda name, default=None: expr.number(d.get(name, default), scope)  # noqa: E731
    still = np.eye(3)
    if r.kind == "symmetry":
        return [(m, np.zeros(3)) for m in group(r.group)]
    if r.kind in ("grid", "hex"):
        nx, ny, nz = (_count(d, n, scope, 1) for n in ("nx", "ny", "nz"))
        if nx * ny * nz > MAX_COPIES:
            raise TooMany(nx * ny * nz)
        ij = np.array([[i, j, k] for j in range(ny) for k in range(nz) for i in range(nx)], np.float64)
        if r.kind == "grid":
            at = ij * [num("dx", 0), num("dy", 0), num("dz", 0)]
        else:
            s = num("spacing")
            at = np.column_stack([(ij[:, 0] + 0.5 * (ij[:, 2] % 2)) * s, ij[:, 1] * num("dy", 0), ij[:, 2] * s * 3 ** 0.5 / 2])
        at -= (at.min(axis=0) + at.max(axis=0)) / 2
        return [(still, p) for p in at]
    n = _count(d, "count", scope)
    if r.kind == "ring":
        turn, radius, start = num("turn", 360), num("radius"), num("start", 0)
        step = turn / n if abs(abs(turn) - 360) < 1e-9 else (turn / (n - 1) if n > 1 else 0)
        rot = [about_y(start + k * step) for k in range(n)]
        return [(m, m @ [radius, 0, 0]) for m in rot]
    if r.kind == "helix":
        turns, radius, pitch = num("turns"), num("radius"), num("pitch")
        u = np.linspace(0, 1, n) if n > 1 else np.array([0.5])
        rot = [about_y(360 * turns * x) for x in u]
        return [(m, m @ [radius, 0, 0] + [0, (x - 0.5) * turns * pitch, 0]) for m, x in zip(rot, u)]
    if r.kind == "stack":
        step, twist = num("step"), num("twist", 0)
        return [(about_y(k * twist), np.array([0, (k - (n - 1) / 2) * step, 0])) for k in range(n)]
    if r.kind == "on_sphere":
        radius, jitter = num("radius"), num("jitter", 0)
        pts = sphere_points(n)
        if jitter:
            pts = pts + np.random.default_rng(0).normal(size=pts.shape) * jitter
            pts /= np.linalg.norm(pts, axis=1, keepdims=True)
        return [(to_axis(p), p * radius) for p in pts]
    size = np.array([num("x"), num("y"), num("z")])
    return [(still, p) for p in _scatter(n, size, num("gap", 0), int(num("seed", 0)))]


def placed(solid: Solid, scope: dict) -> list[Transform]:
    """입체의 모든 자리."""
    return spread([(to_axis([expr.number(v, scope) for v in solid.axis]) @ about_y(expr.number(solid.spin, scope)),
                    np.array([expr.number(v, scope) for v in solid.position]))], solid.repeats, scope)


def spread(out: list[Transform], repeats: list[Repeat], scope: dict) -> list[Transform]:
    """자리 목록을 되풀이마다 겹쳐 늘린다."""
    for r in repeats:
        outer = transforms(r, scope)
        if len(outer) * len(out) > MAX_COPIES:
            raise TooMany(len(outer) * len(out))
        out = [(m @ rot, m @ at + move) for m, move in outer for rot, at in out]
    return out
