"""입체 하나(자기 좌표, 긴 축 +Y, 가운데 원점): 부호 거리(안쪽 음수) · 차지하는 상자 · 바로 만드는 메시.

- 부호 거리는 깎기 · 껍질 · 씌우기처럼 다른 입체와 섞을 때 쓴다(distance).
- 깎이지 않은 단순한 입체는 격자 없이 바로 메시로 만들어 모서리가 또렷하다(direct).
"""

import math
from functools import lru_cache
from itertools import permutations, product

import numpy as np

from app.composed import expr
from app.composed.schema import Facet, Solid
from app.render import geometry as g

FAR = 1e30
PATH_SAMPLES = 240


class Shape:
    """식을 모두 수로 바꾼 입체."""

    def __init__(self, solid: Solid, scope: dict):
        self.kind, self.solid, self.scope = solid.kind, solid, scope
        self.d = {name: expr.number(value, scope) for name, value in solid.dims.items()}
        for name in ("radius", "x", "y", "z", "height", "length", "tube", "cell", "wall", "bottom", "width"):
            if name in self.d and (self.d[name] < 0 or (self.d[name] == 0 and name != "bottom")):
                raise expr.ExprError(str(solid.dims[name]), "size_not_positive", name)
        self.round = max(0.0, self.d.get("round", 0.0))
        self.points = np.array([[expr.number(v, scope) for v in p] for p in solid.points], np.float64) if solid.points else None
        if "width" in self.d and len(self.points) > 2:  # 가운데 선은 부드러운 곡선으로
            self.points = g.catmull_rom(np.column_stack([self.points[:, 0], np.zeros(len(self.points)), self.points[:, 1]]), per=5)[:, [0, 2]]
        self.planes = _planes(solid.facets, scope) if solid.facets else None
        self.line = self._line() if solid.kind == "tube" else None

    def _line(self) -> np.ndarray:
        """관의 가운데 선."""
        d = self.d
        if "turns" in d:
            n = max(24, int(math.ceil(abs(d["turns"]) * 64)))
            t = np.linspace(0, 1, min(n, 4000) + 1)
            a = 2 * np.pi * d["turns"] * t
            # 오른손 나선: +Y 로 오르며 +Y 둘레로 오른손 회전
            return np.column_stack([d["coil_radius"] * np.cos(a), (t - 0.5) * d["turns"] * d["pitch"], -d["coil_radius"] * np.sin(a)])
        if self.solid.path is not None:
            t = np.linspace(0, 1, int(min(max(d.get("samples", PATH_SAMPLES), 8), 2000)))
            scope = {**self.scope, "t": t}
            return np.column_stack([np.broadcast_to(expr.array(v, scope), t.shape) for v in self.solid.path])
        pts = self.points
        return g.catmull_rom(pts, per=12) if len(pts) > 2 else pts

    def box(self) -> tuple[np.ndarray, np.ndarray] | None:
        """(가장 작은 좌표, 가장 큰 좌표). 끝없는 모양(network)은 None."""
        d, k = self.d, self.kind
        if k == "network":
            return None
        if k in ("ellipsoid", "box", "implicit"):
            half = np.array([d["x"], d["y"], d["z"]]) / 2
        elif k == "sphere":
            half = np.full(3, d["radius"])
        elif k in ("cylinder", "prism"):
            half = np.array([d["radius"], d["height"] / 2, d["radius"]])
        elif k == "cone":
            r = max(d["bottom"], d["top"])
            half = np.array([r, d["height"] / 2, r])
        elif k == "capsule":
            half = np.array([d["radius"], max(d["length"] / 2, d["radius"]), d["radius"]])
        elif k == "torus":
            half = np.array([d["radius"] + d["tube"], d["tube"], d["radius"] + d["tube"]])
        elif k == "polyhedron":
            pts = _corners(self.planes)
            return pts.min(axis=0), pts.max(axis=0)
        elif k == "extrude":
            lo, hi = self.points.min(axis=0), self.points.max(axis=0)
            h, w = d["height"] / 2, d.get("width", 0) / 2
            lo, hi = lo - w, hi + w
            return np.array([lo[0], -h, lo[1]]), np.array([hi[0], h, hi[1]])
        elif k == "revolve":
            r = np.abs(self.points[:, 0]).max()
            return np.array([-r, self.points[:, 1].min(), -r]), np.array([r, self.points[:, 1].max(), r])
        else:  # tube
            return self.line.min(axis=0) - d["radius"], self.line.max(axis=0) + d["radius"]
        return -half, half

    def thinnest(self) -> float:
        """가장 얇은 길이(격자 칸이 이보다 성기면 모양이 사라진다)."""
        d, k = self.d, self.kind
        if k in ("ellipsoid", "box"):
            return min(d["x"], d["y"], d["z"])
        if k == "network":
            return d["wall"]
        if k == "tube":
            return 2 * d["radius"]
        if k == "torus":
            return 2 * d["tube"]
        if k in ("cylinder", "prism"):
            return min(2 * d["radius"], d["height"])
        if k in ("sphere", "capsule"):
            return 2 * d["radius"]
        if "width" in d:
            return min(d["width"], d["height"])
        box = self.box()
        return float((box[1] - box[0]).min())

    def distance(self, p: np.ndarray) -> np.ndarray:
        """점들(…, 3)에서 겉까지 거리. 안쪽은 음수(타원체 · 수식 모양은 근사)."""
        d, k, rc = self.d, self.kind, self.round
        x, y, z = p[..., 0], p[..., 1], p[..., 2]
        if k == "sphere":
            return np.sqrt(x * x + y * y + z * z) - d["radius"]
        if k == "ellipsoid":
            r = np.array([d["x"], d["y"], d["z"]]) / 2
            k0 = np.sqrt((x / r[0]) ** 2 + (y / r[1]) ** 2 + (z / r[2]) ** 2)
            k1 = np.sqrt((x / r[0] ** 2) ** 2 + (y / r[1] ** 2) ** 2 + (z / r[2] ** 2) ** 2)
            return np.where(k1 > 1e-12, k0 * (k0 - 1) / np.maximum(k1, 1e-12), -r.min())
        if k == "box":
            rc = min(rc, 0.499 * min(d["x"], d["y"], d["z"]))
            return _join([np.abs(v) - s / 2 + rc for v, s in ((x, d["x"]), (y, d["y"]), (z, d["z"]))]) - rc
        if k == "cylinder":
            rc = min(rc, 0.499 * d["height"], 0.99 * d["radius"])
            return _join([np.hypot(x, z) - d["radius"] + rc, np.abs(y) - d["height"] / 2 + rc]) - rc
        if k == "cone":
            return _cone(np.hypot(x, z), y, d["bottom"], d["top"], d["height"] / 2)
        if k == "capsule":
            h = max(0.0, d["length"] / 2 - d["radius"])
            return np.sqrt(x * x + (y - np.clip(y, -h, h)) ** 2 + z * z) - d["radius"]
        if k == "prism":
            n = max(3, int(round(d["sides"])))
            rc = min(rc, 0.45 * d["height"], 0.45 * d["radius"])
            flat = d["radius"] * math.cos(math.pi / n) - rc
            angles = (np.arange(n) + 0.5) * 2 * np.pi / n
            side = np.max([x * math.cos(a) - z * math.sin(a) for a in angles], axis=0) - flat
            return _join([side, np.abs(y) - d["height"] / 2 + rc]) - rc
        if k == "torus":
            return np.hypot(np.hypot(x, z) - d["radius"], y) - d["tube"]
        if k == "polyhedron":
            out = np.full(x.shape, -FAR)
            for nx, ny, nz, dist in self.planes:
                out = np.maximum(out, x * nx + y * ny + z * nz - dist)
            if rc <= 0:
                return out
            # 모서리 둥글리기: 면들이 만나는 곳을 부드러운 최댓값으로(반지름 rc 정도)
            soft = sum(np.exp(np.clip((x * nx + y * ny + z * nz - dist - out) / (rc * 0.35), -40, 0)) for nx, ny, nz, dist in self.planes)
            return out + rc * 0.35 * np.log(soft)
        if k == "extrude":
            rc = min(rc, 0.45 * d["height"], 0.45 * d.get("width", FAR))
            flat = _stroke(x, z, self.points) - d["width"] / 2 if "width" in d else _polygon(x, z, self.points)
            return _join([flat + rc, np.abs(y) - d["height"] / 2 + rc]) - rc
        if k == "revolve":
            return _polygon(np.hypot(x, z), y, self.points)
        if k == "tube":
            from scipy.spatial import cKDTree

            length = np.linalg.norm(np.diff(self.line, axis=0), axis=1).sum()
            fine = _resample(self.line, int(min(max(length / max(d["radius"], 1e-9) * 5, 40), 20_000)))
            return cKDTree(fine).query(p.reshape(-1, 3), workers=2)[0].reshape(x.shape) - d["radius"]
        if k == "network":
            return _network(self.solid.variant, p * (2 * np.pi / d["cell"])) * d["cell"] / (2 * np.pi) - d["wall"] / 2
        return self._implicit(p)

    def _implicit(self, p: np.ndarray) -> np.ndarray:
        """수식 모양: f / |∇f| 로 거리처럼 만든다. 살필 상자 밖은 없는 것."""
        size = np.array([self.d["x"], self.d["y"], self.d["z"]])
        step = float(size.min()) * 1e-4

        def f(q):
            out = expr.array(self.solid.formula, {**self.scope, "x": q[..., 0], "y": q[..., 1], "z": q[..., 2]})
            return np.broadcast_to(out, q.shape[:-1])

        value = f(p)
        slope = np.sqrt(sum(((f(p + e) - value) / step) ** 2 for e in np.eye(3) * step))
        near = np.clip(value / np.maximum(slope, 1e-9), -size.max(), size.max())
        return np.maximum(near, _join([np.abs(p[..., i]) - size[i] / 2 for i in range(3)]))

    def direct(self, many: int) -> tuple[np.ndarray, np.ndarray] | None:
        """격자 없이 만든 메시(못 만들면 None). many = 놓을 개수(많으면 둥근 면을 성기게)."""
        d, k = self.d, self.kind
        if self.round > 0 or k in ("network", "implicit") or "width" in d:
            return None
        around = 96 if many <= 4 else 48 if many <= 60 else 24 if many <= 1500 else 14
        if k in ("sphere", "ellipsoid"):
            verts, faces = g.icosphere(5 if many <= 4 else 4 if many <= 40 else 3 if many <= 400 else 2)
            return np.asarray(verts) * (d["radius"] if k == "sphere" else np.array([d["x"], d["y"], d["z"]]) / 2), np.asarray(faces)
        if k == "box":
            hx, hy, hz = d["x"] / 2, d["y"] / 2, d["z"] / 2
            return _hull(np.array(list(product((-hx, hx), (-hy, hy), (-hz, hz)))))
        if k == "polyhedron":
            return _hull(_corners(self.planes))
        if k == "prism":
            n = max(3, int(round(d["sides"])))
            a = np.arange(n) * 2 * np.pi / n
            ring = np.column_stack([np.cos(a), np.zeros(n), -np.sin(a)]) * d["radius"]
            return _hull(np.vstack([ring + [0, s * d["height"] / 2, 0] for s in (-1, 1)]))
        if k == "cylinder":
            return _lathe([(0, -d["height"] / 2), (d["radius"], -d["height"] / 2), (d["radius"], d["height"] / 2), (0, d["height"] / 2)], around)
        if k == "cone":
            return _lathe([(0, -d["height"] / 2), (d["bottom"], -d["height"] / 2), (d["top"], d["height"] / 2), (0, d["height"] / 2)], around)
        if k == "capsule":
            h = max(0.0, d["length"] / 2 - d["radius"])
            a = np.linspace(0, np.pi / 2, around // 8 + 2)
            low = [(d["radius"] * math.sin(t), -h - d["radius"] * math.cos(t)) for t in a]
            return _lathe([*low, *[(r, -v) for r, v in low[::-1]]], around)
        if k == "torus":
            a = np.linspace(0, 2 * np.pi, around // 2 + 1)
            return _lathe([(d["radius"] + d["tube"] * math.cos(t), d["tube"] * math.sin(t)) for t in a], around)
        if k == "revolve":
            profile = self.points
            return _lathe([*profile, profile[0]], around)
        if k == "extrude":
            return _extrude(self.points, d["height"])
        return _pipe(self.line, d["radius"], max(8, around // 4))


# ---------- 거리 계산 도우미 ----------

def _join(parts: list[np.ndarray]) -> np.ndarray:
    """서로 수직인 방향들의 거리 → 모서리까지 맞는 거리."""
    top = np.max(parts, axis=0)
    return np.sqrt(sum(np.maximum(v, 0) ** 2 for v in parts)) + np.minimum(top, 0)


def _cone(r: np.ndarray, y: np.ndarray, bottom: float, top: float, h: float) -> np.ndarray:
    """잘린 원뿔."""
    k2 = np.array([top - bottom, 2 * h])
    cax = r - np.minimum(r, np.where(y < 0, bottom, top))
    cay = np.abs(y) - h
    t = np.clip(((top - r) * k2[0] + (h - y) * k2[1]) / (k2 @ k2), 0, 1)
    cbx, cby = r - top + k2[0] * t, y - h + k2[1] * t
    sign = np.where((cbx < 0) & (cay < 0), -1.0, 1.0)
    return sign * np.sqrt(np.minimum(cax ** 2 + cay ** 2, cbx ** 2 + cby ** 2))


def _stroke(u: np.ndarray, v: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """평면에서 꺾인 선까지 거리."""
    best = np.full(u.shape, FAR)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        ex, ey = bx - ax, by - ay
        t = np.clip(((u - ax) * ex + (v - ay) * ey) / max(ex * ex + ey * ey, 1e-30), 0, 1)
        best = np.minimum(best, (u - ax - ex * t) ** 2 + (v - ay - ey * t) ** 2)
    return np.sqrt(best)


def _polygon(u: np.ndarray, v: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """평면 윤곽까지 거리(안쪽 음수)."""
    best = np.full(u.shape, FAR)
    inside = np.zeros(u.shape, bool)
    for (ax, ay), (bx, by) in zip(pts, np.roll(pts, -1, axis=0)):
        ex, ey = bx - ax, by - ay
        if ex == ey == 0:
            continue
        wx, wy = u - ax, v - ay
        t = np.clip((wx * ex + wy * ey) / (ex * ex + ey * ey), 0, 1)
        best = np.minimum(best, (wx - ex * t) ** 2 + (wy - ey * t) ** 2)
        if ey != 0:
            inside ^= ((ay > v) != (by > v)) & (u < ex * (v - ay) / ey + ax)
    return np.where(inside, -1.0, 1.0) * np.sqrt(best)


def _network(variant: str, q: np.ndarray) -> np.ndarray:
    """주기 극소 곡면까지 거리(근사: |f| / |∇f|)."""
    (sx, cx), (sy, cy), (sz, cz) = ((np.sin(q[..., i]), np.cos(q[..., i])) for i in range(3))
    if variant == "diamond":
        f = cx * cy * cz - sx * sy * sz
        grad = (-sx * cy * cz - cx * sy * sz, -cx * sy * cz - sx * cy * sz, -cx * cy * sz - sx * sy * cz)
    elif variant == "primitive":
        f, grad = cx + cy + cz, (-sx, -sy, -sz)
    else:
        f = sx * cy + sy * cz + sz * cx
        grad = (cx * cy - sz * sx, cy * cz - sx * sy, cz * cx - sy * sz)
    return np.abs(f) / np.maximum(np.sqrt(sum(v * v for v in grad)), 0.25)


def _resample(line: np.ndarray, n: int) -> np.ndarray:
    at = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    s = np.linspace(0, at[-1], n)
    return np.column_stack([np.interp(s, at, line[:, i]) for i in range(3)])


# ---------- 결정면 ----------

@lru_cache(maxsize=256)
def _family(h: int, k: int, l: int, family: bool) -> tuple[tuple[float, float, float], ...]:  # noqa: E741 - 밀러 지수
    """{hkl} 의 방향들(단위 길이)."""
    if family:
        hkl = {tuple(s * v for s, v in zip(signs, p)) for p in permutations((h, k, l)) for signs in product((1, -1), repeat=3)}
    else:
        hkl = {(h, k, l), (-h, -k, -l)}
    size = math.sqrt(h * h + k * k + l * l)
    return tuple((a / size, b / size, c / size) for a, b, c in sorted(hkl))


def _planes(facets: list[Facet], scope: dict) -> np.ndarray:
    rows = []
    for f in facets:
        distance = expr.number(f.distance, scope)
        if distance <= 0:
            raise expr.ExprError(str(f.distance), "size_not_positive", "distance")
        rows += [(*n, distance) for n in _family(f.h, f.k, f.l, f.family)]
    return np.asarray(rows, np.float64)


def _corners(planes: np.ndarray) -> np.ndarray:
    """면들이 둘러싼 입체의 꼭짓점. 닫히지 않으면 오류."""
    from scipy.spatial import HalfspaceIntersection, QhullError

    try:
        pts = HalfspaceIntersection(np.column_stack([planes[:, :3], -planes[:, 3]]), np.zeros(3)).intersections
    except QhullError as exc:
        raise expr.ExprError("facets", "facets_not_closed") from exc
    if not np.isfinite(pts).all() or np.abs(pts).max() > 1e4 * planes[:, 3].max():
        raise expr.ExprError("facets", "facets_not_closed")
    return np.unique(np.round(pts, 9), axis=0)


# ---------- 바로 만드는 메시 ----------

def _hull(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    from scipy.spatial import ConvexHull

    hull = ConvexHull(pts)
    faces = hull.simplices.copy()
    a, b, c = (pts[faces[:, i]] for i in range(3))
    wrong = np.einsum("ij,ij->i", np.cross(b - a, c - a), hull.equations[:, :3]) < 0
    faces[wrong] = faces[wrong][:, ::-1]
    return pts, faces


def _lathe(profile, sides: int) -> tuple[np.ndarray, np.ndarray]:
    """(반지름, 높이) 윤곽을 Y 축 둘레로 돌린 겉면. 겹친 점은 나중에 합쳐진다."""
    p = np.asarray(profile, np.float64)
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    verts = np.stack([np.outer(p[:, 0], np.cos(a)), np.repeat(p[:, 1:2], sides, axis=1), -np.outer(p[:, 0], np.sin(a))], axis=-1).reshape(-1, 3)
    i, k = np.meshgrid(np.arange(len(p) - 1), np.arange(sides), indexing="ij")
    lo, hi, nxt = i * sides, (i + 1) * sides, (k + 1) % sides
    faces = np.concatenate([np.stack([lo + k, lo + nxt, hi + nxt], -1).reshape(-1, 3), np.stack([lo + k, hi + nxt, hi + k], -1).reshape(-1, 3)])
    return verts, faces


def _pipe(line: np.ndarray, radius: float, sides: int) -> tuple[np.ndarray, np.ndarray]:
    """선을 따라가는 관(양 끝 막음)."""
    verts, faces = g.tube(line, radius, sides=sides)[:2]
    if not len(faces):
        raise expr.ExprError("points", "size_not_positive", "points")
    k, last, n = np.arange(sides), len(verts) - sides, len(verts)
    k2 = (k + 1) % sides
    verts = np.vstack([verts, verts[:sides].mean(axis=0), verts[last:].mean(axis=0)])
    caps = [np.column_stack([k, k2, np.full(sides, n)]), np.column_stack([last + k2, last + k, np.full(sides, n + 1)])]
    return verts, np.concatenate([faces, *caps])


def _extrude(outline: np.ndarray, height: float) -> tuple[np.ndarray, np.ndarray]:
    import pyvista as pv

    n = len(outline)
    flat = np.column_stack([outline[:, 0], np.zeros(n), outline[:, 1]])
    cap = np.asarray(pv.PolyData(flat, faces=np.r_[n, np.arange(n)]).triangulate().faces).reshape(-1, 4)[:, 1:]
    verts = np.vstack([flat - [0, height / 2, 0], flat + [0, height / 2, 0]])
    k = np.arange(n)
    k2 = (k + 1) % n
    sides = np.concatenate([np.column_stack([k, k2, k2 + n]), np.column_stack([k, k2 + n, k + n])])
    area = np.sum(outline[:, 0] * np.roll(outline[:, 1], -1) - np.roll(outline[:, 0], -1) * outline[:, 1])
    if area > 0:  # XZ 에서 이 방향이면 옆면이 안쪽을 본다
        sides = sides[:, ::-1]
    a, b, c = (flat[cap[:, i]] for i in range(3))
    up = np.cross(b - a, c - a)[:, 1] > 0
    top, bottom = cap.copy(), cap.copy()
    top[~up] = top[~up][:, ::-1]
    bottom[up] = bottom[up][:, ::-1]
    return verts, np.concatenate([bottom, top + n, sides])
