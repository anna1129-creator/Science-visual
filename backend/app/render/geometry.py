"""렌더용 삼각형 메시 만들기(numpy). Blender 는 이 배열로 메시만 만들면 된다.

모든 함수는 (꼭짓점 (n,3), 삼각형 (m,3), owner (n,)) 를 돌려준다.
owner 는 꼭짓점마다 원래 데이터의 몇 번째 점(또는 화살표 · 원자)에서 왔는지 — 값과 색을 그대로 옮기는 데 쓴다.
모양을 만드는 것이지 데이터 값을 바꾸지 않는다.
"""

import math

import numpy as np

Mesh = tuple[np.ndarray, np.ndarray, np.ndarray]


def _empty() -> Mesh:
    return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), np.zeros(0, dtype=np.int64)


def icosphere(level: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """반지름 1 의 정이십면체 구(level 번 나눔)."""
    t = (1 + math.sqrt(5)) / 2
    verts = [[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
             [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]]
    faces = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6],
             [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10],
             [8, 6, 7], [9, 8, 1]]
    v = [np.array(p, dtype=np.float64) / np.linalg.norm(p) for p in verts]
    for _ in range(level):
        cache: dict[tuple[int, int], int] = {}
        out = []

        def mid(a: int, b: int) -> int:
            key = (min(a, b), max(a, b))
            if key not in cache:
                m = (v[a] + v[b]) / 2
                v.append(m / np.linalg.norm(m))
                cache[key] = len(v) - 1
            return cache[key]

        for a, b, c in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            out += [[a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]]
        faces = out
    return np.asarray(v), np.asarray(faces, dtype=np.int64)


def spheres(centers: np.ndarray, radii: np.ndarray | float, level: int = 1) -> Mesh:
    """점마다 작은 구."""
    centers = np.asarray(centers, dtype=np.float64).reshape(-1, 3)
    if len(centers) == 0:
        return _empty()
    tv, tf = icosphere(level)
    radii = np.broadcast_to(np.asarray(radii, dtype=np.float64), (len(centers),))
    verts = (tv[None, :, :] * radii[:, None, None] + centers[:, None, :]).reshape(-1, 3)
    faces = (tf[None, :, :] + (np.arange(len(centers)) * len(tv))[:, None, None]).reshape(-1, 3)
    owner = np.repeat(np.arange(len(centers)), len(tv))
    return verts, faces, owner


def _perpendicular(d: np.ndarray) -> np.ndarray:
    """d 와 수직인 단위 벡터."""
    ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    n = np.cross(d, ref)
    return n / np.linalg.norm(n)


def tube(path: np.ndarray, radius: float, sides: int = 8, owners: np.ndarray | None = None) -> Mesh:
    """점들을 잇는 관. 틀은 회전을 최소로 옮겨 가며(parallel transport) 꼬이지 않게 한다."""
    path = np.asarray(path, dtype=np.float64)
    keep = np.concatenate([[True], np.linalg.norm(np.diff(path, axis=0), axis=1) > 1e-12])
    path = path[keep]
    owners = (np.arange(len(keep)) if owners is None else np.asarray(owners))[keep]
    if len(path) < 2:
        return _empty()
    tangents = np.gradient(path, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
    normal = _perpendicular(tangents[0])
    angles = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    rings = []
    for i, t in enumerate(tangents):
        if i:
            normal = normal - np.dot(normal, t) * t
            length = np.linalg.norm(normal)
            normal = normal / length if length > 1e-12 else _perpendicular(t)
        binormal = np.cross(t, normal)
        rings.append(path[i] + radius * (np.cos(angles)[:, None] * normal + np.sin(angles)[:, None] * binormal))
    verts = np.concatenate(rings)
    faces = []
    for i in range(len(path) - 1):
        a, b = i * sides, (i + 1) * sides
        for s in range(sides):
            s2 = (s + 1) % sides
            faces += [[a + s, b + s, b + s2], [a + s, b + s2, a + s2]]
    return verts, np.asarray(faces, dtype=np.int64), np.repeat(owners, sides)


def merge(parts: list[Mesh]) -> Mesh:
    """여러 메시를 하나로."""
    parts = [p for p in parts if len(p[0])]
    if not parts:
        return _empty()
    verts, faces, owners, offset = [], [], [], 0
    for v, f, o in parts:
        verts.append(v)
        faces.append(f + offset)
        owners.append(o)
        offset += len(v)
    return np.concatenate(verts), np.concatenate(faces), np.concatenate(owners)


def chains(segments: np.ndarray) -> list[list[int]]:
    """선분 (a, b) → 이어진 점 번호 목록."""
    out: list[list[int]] = []
    current: list[int] = []
    for a, b in np.asarray(segments).reshape(-1, 2).tolist():
        if current and current[-1] == a:
            current.append(b)
        else:
            if len(current) > 1:
                out.append(current)
            current = [a, b]
    if len(current) > 1:
        out.append(current)
    return out


def lines(positions: np.ndarray, segments: np.ndarray, radius: float, sides: int = 8) -> Mesh:
    """선분 → 이어진 관(꼭짓점 owner 는 원래 점 번호)."""
    parts = [tube(positions[c], radius, sides, owners=np.asarray(c)) for c in chains(segments)]
    return merge(parts)


def cone(sides: int = 10) -> tuple[np.ndarray, np.ndarray]:
    """밑면 중심이 원점, 꼭짓점이 +Y 1 인 원뿔(반지름 0.12, 화면 ConeGeometry(0.12, 1, 10) 과 같은 크기)."""
    angles = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    ring = np.column_stack([0.12 * np.cos(angles), np.zeros(sides), 0.12 * np.sin(angles)])
    verts = np.vstack([ring, [[0, 1, 0]], [[0, 0, 0]]])
    apex, center = sides, sides + 1
    faces = [[i, apex, (i + 1) % sides] for i in range(sides)] + [[i, (i + 1) % sides, center] for i in range(sides)]
    return verts, np.asarray(faces, dtype=np.int64)


def _rotation_from_up(d: np.ndarray) -> np.ndarray:
    """+Y 를 단위 벡터 d 로 돌리는 회전 행렬."""
    up = np.array([0.0, 1.0, 0.0])
    v = np.cross(up, d)
    c = float(np.dot(up, d))
    if np.linalg.norm(v) < 1e-12:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k * (1 / (1 + c))


def arrows(positions: np.ndarray, vectors: np.ndarray, max_magnitude: float, base_length: float) -> Mesh:
    """화살표(원뿔). 길이 = |v| / 최대 |v| × 기준 길이 — 화면 glyphMatrices 와 같은 규칙. 크기 0 은 그리지 않는다."""
    tv, tf = cone()
    parts = []
    for i, (p, vec) in enumerate(zip(np.asarray(positions, float), np.asarray(vectors, float))):
        magnitude = float(np.linalg.norm(vec))
        if not (magnitude > 0) or not (max_magnitude > 0):
            continue
        length = magnitude / max_magnitude * base_length
        verts = (tv * length) @ _rotation_from_up(vec / magnitude).T + p
        parts.append((verts, tf.copy(), np.full(len(tv), i)))
    return merge(parts)


def box(size: list[float]) -> Mesh:
    """가운데가 원점인 상자."""
    sx, sy, sz = (s / 2 for s in size)
    v = np.array([[-sx, -sy, -sz], [sx, -sy, -sz], [sx, sy, -sz], [-sx, sy, -sz], [-sx, -sy, sz], [sx, -sy, sz], [sx, sy, sz], [-sx, sy, sz]])
    f = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [3, 6, 2], [3, 7, 6], [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]])
    return v.astype(np.float64), f, np.zeros(8, dtype=np.int64)


def plane(size: list[float]) -> Mesh:
    """XY 평면(화면 planeGeometry 와 같은 방향)."""
    sx, sy = size[0] / 2, size[1] / 2
    v = np.array([[-sx, -sy, 0], [sx, -sy, 0], [sx, sy, 0], [-sx, sy, 0]], dtype=np.float64)
    return v, np.array([[0, 1, 2], [0, 2, 3]]), np.zeros(4, dtype=np.int64)


def ellipsoid(size: list[float]) -> Mesh:
    """지름이 size 인 구(크기 칸으로 늘린 것)."""
    v, f = icosphere(3)
    return v * (np.asarray(size) / 2), f, np.zeros(len(v), dtype=np.int64)


def helix_points(h: dict, per_turn: int = 64) -> np.ndarray:
    """나선 중심선. 화면 helixPoint 와 같은 식: 오른손 (r cos t, p t/2π − h/2, −r sin t)."""
    count = max(2, int(math.ceil(h["turns"] * per_turn)) + 1)
    t = np.linspace(0, 2 * math.pi * h["turns"], count)
    height = h["turns"] * h["pitch"]
    sign = -1.0 if h["handedness"] == "right" else 1.0
    return np.column_stack([h["radius"] * np.cos(t), h["pitch"] * t / (2 * math.pi) - height / 2, sign * h["radius"] * np.sin(t)])


def catmull_rom(points: np.ndarray, per: int = 8, closed: bool = False) -> np.ndarray:
    """점들을 지나는 부드러운 곡선(Catmull-Rom, 화면의 CatmullRomCurve3 와 같은 성질)."""
    p = np.asarray(points, dtype=np.float64)
    if closed:
        p = np.vstack([p, p[:1]])
    if len(p) < 3:
        return p
    ext = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(per):
            u = s / per
            out.append(0.5 * (2 * p1 + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (3 * p1 - p0 - 3 * p2 + p3) * u ** 3))
    out.append(p[-1])
    return np.asarray(out)


def drawn_tube(t: dict) -> Mesh:
    """그린 선 → 관(점 사이를 부드럽게 또는 꺾인 선 그대로)."""
    pts = np.asarray(t["points"], dtype=np.float64)
    path = catmull_rom(pts, 8, bool(t.get("closed"))) if t.get("smooth", True) else (np.vstack([pts, pts[:1]]) if t.get("closed") else pts)
    v, f, _ = tube(path, float(t["radius"]), sides=12)
    return v, f, np.zeros(len(v), dtype=np.int64)


def helix(h: dict) -> Mesh:
    """나선 관."""
    v, f, _ = tube(helix_points(h), h["tube_radius"], sides=12)
    return v, f, np.zeros(len(v), dtype=np.int64)
