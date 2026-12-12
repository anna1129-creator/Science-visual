"""3D 모양 → 편집할 수 있는 2D 조각. 사진으로 굽지 않고, 밝기 단계마다 색 면 하나(패스)로 만든다.

- 평평한 면으로 된 결정(facets): 보이는 면마다 조각 하나 → 면 색을 따로 바꿀 수 있다.
- 굽은 모양(mesh): 정면에서 본 밝기를 몇 단계로 나누고 단계마다 윤곽선을 딴다. 맨 아래 조각이 바깥 윤곽 전체다.
좌표는 가운데가 (0, 0), 긴 쪽 반폭이 1 인 단위(아래가 +y). 쓰는 쪽에서 크기와 자리를 준다.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np

LIGHT = np.array([-0.38, 0.62, 0.92])
LIGHT = LIGHT / np.linalg.norm(LIGHT)
GRID = 420


@dataclass
class Piece:
    """조각 하나: 이어진 윤곽들(점 배열)과 밝기(0 어두움 ~ 1 밝음)."""

    loops: list[np.ndarray]
    tone: float
    outline: bool = False


def view(yaw: float, pitch: float) -> np.ndarray:
    """보는 방향(도): 먼저 세로축으로 돌리고, 위에서 내려다보게 기울인다."""
    a, b = np.radians(yaw), np.radians(pitch)
    ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    return rx @ ry


def _family(h: int, k: int, l: int) -> np.ndarray:  # noqa: E741 - 밀러 지수
    from itertools import permutations
    out = {tuple(s * v for s, v in zip(signs, p)) for p in permutations((h, k, l)) for signs in product((1, -1), repeat=3)}
    n = np.array(sorted(out), np.float64)
    return n / np.linalg.norm(n, axis=1, keepdims=True)


# 결정 모양 = {hkl} 면 무리와 중심에서 거리(비율)
CRYSTALS = {
    "cube": [((1, 0, 0), 1.0)],
    "octahedron": [((1, 1, 1), 1.0)],
    "rhombic_dodecahedron": [((1, 1, 0), 1.0)],
    "cuboctahedron": [((1, 0, 0), 1.0), ((1, 1, 1), 2 / 3 ** 0.5)],
}


def crystal_faces(shape: str) -> list[tuple[np.ndarray, np.ndarray]]:
    """결정의 면 목록 [(법선, 꼭짓점들)]."""
    from scipy.spatial import HalfspaceIntersection

    planes = np.vstack([np.column_stack([_family(*hkl), np.full(len(_family(*hkl)), d)]) for hkl, d in CRYSTALS[shape]])
    points = HalfspaceIntersection(np.column_stack([planes[:, :3], -planes[:, 3]]), np.zeros(3)).intersections
    points = np.unique(np.round(points, 9), axis=0)
    faces = []
    for *n, d in planes:
        on = points[np.abs(points @ n - d) < 1e-6]
        if len(on) < 3:
            continue
        n = np.asarray(n)
        u = np.cross(n, [0.3, 0.5, 0.8])
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        mid = on.mean(axis=0)
        faces.append((n, on[np.argsort(np.arctan2((on - mid) @ v, (on - mid) @ u))]))
    return faces


def _tone(normals: np.ndarray) -> np.ndarray:
    return np.clip(0.18 + 0.82 * np.clip(normals @ LIGHT, 0, 1), 0, 1)


def crystal(shape: str, yaw: float = 28.0, pitch: float = 24.0) -> list[Piece]:
    rot = view(yaw, pitch)
    faces = [(rot @ n, pts @ rot.T) for n, pts in crystal_faces(shape)]
    reach = max(np.abs(pts[:, :2]).max() for _, pts in faces)
    seen = sorted(((n, p) for n, p in faces if n[2] > 1e-3), key=lambda f: f[1][:, 2].mean())
    return [Piece([np.column_stack([p[:, 0], -p[:, 1]]) / reach], float(_tone(n)), True) for n, p in seen]


def sphere(steps: int = 5) -> list[Piece]:
    """둥근 입자: 바깥 원 + 빛 쪽으로 옮겨 가며 작아지는 밝은 원."""
    t = np.linspace(0, 2 * np.pi, 49)[:-1]
    ring = np.column_stack([np.cos(t), np.sin(t)])
    out = []
    for i in range(steps):
        f = i / (steps - 1)
        out.append(Piece([ring * (1 - 0.82 * f) + np.array([-0.30, -0.38]) * f], 0.3 + 0.65 * f, i == 0))
    return out


def _raster(verts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """삼각형들을 화면 격자에 찍어 (보이는 곳, 밝기). 삼각형마다 넓이만큼 점을 뿌리고 가장 앞 점만 남긴다."""
    from scipy import ndimage

    tri = verts[faces]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(normal, axis=1)
    keep = size > 1e-12
    tri, normal = tri[keep], normal[keep] / size[keep, None]
    front = normal[:, 2] > 0  # 닫힌 모양이라 앞을 보는 면만 보인다
    tri, normal = tri[front], normal[front]
    scale = GRID / 2 * 0.94
    p = tri[..., :2] * [scale, -scale] + GRID / 2
    area = np.abs((p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 1, 1] - p[:, 0, 1]) * (p[:, 2, 0] - p[:, 0, 0])) / 2
    count = np.minimum(np.ceil(area * 4).astype(int) + 2, 200_000)
    owner = np.repeat(np.arange(len(tri)), count)
    k = np.arange(len(owner), dtype=np.float64)
    a, b = np.modf(k * 0.7548776662466927)[0], np.modf(k * 0.5698402909980532)[0]
    flip = a + b > 1
    a[flip], b[flip] = 1 - a[flip], 1 - b[flip]
    at = tri[owner, 0] + a[:, None] * (tri[owner, 1] - tri[owner, 0]) + b[:, None] * (tri[owner, 2] - tri[owner, 0])
    ix = np.clip((at[:, 0] * scale + GRID / 2).astype(int), 0, GRID - 1)
    iy = np.clip((-at[:, 1] * scale + GRID / 2).astype(int), 0, GRID - 1)
    order = np.argsort(at[:, 2], kind="stable")
    tone = np.full((GRID, GRID), np.nan)
    tone[iy[order], ix[order]] = _tone(normal)[owner[order]]
    depth = np.full((GRID, GRID), np.nan)
    depth[iy[order], ix[order]] = at[order, 2]
    solid = ndimage.binary_closing(np.isfinite(tone), iterations=2)
    near = ndimage.distance_transform_edt(~np.isfinite(tone), return_distances=False, return_indices=True)
    tone, depth = tone[near[0], near[1]], depth[near[0], near[1]]
    # 둘레보다 깊이 들어간 곳은 그늘(틈 · 구멍이 같은 밝기에 묻히지 않게)
    around = sum(ndimage.gaussian_filter(np.where(solid, depth, depth[solid].mean()), k) for k in (6, 16)) / 2
    shade = np.clip((around - depth) * 3.4, 0, 0.75)
    return solid, ndimage.gaussian_filter(np.clip(tone * (1 - shade), 0, 1), 1.2)


def simplify(loop: np.ndarray, tolerance: float) -> np.ndarray:
    """윤곽선 점 줄이기(Douglas–Peucker). 닫힌 선은 가장 먼 두 점에서 나눈다."""
    if len(loop) < 6:
        return loop
    far = int(np.argmax(np.linalg.norm(loop - loop[0], axis=1)))
    keep = np.zeros(len(loop), bool)
    keep[[0, far, len(loop) - 1]] = True
    stack = [(0, far), (far, len(loop) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        a, d = loop[i], loop[j] - loop[i]
        length = np.linalg.norm(d)
        rel = loop[i + 1:j] - a
        dist = np.abs(rel[:, 0] * d[1] - rel[:, 1] * d[0]) / length if length > 1e-12 else np.linalg.norm(rel, axis=1)
        m = int(np.argmax(dist))
        if dist[m] > tolerance:
            keep[i + 1 + m] = True
            stack += [(i, i + 1 + m), (i + 1 + m, j)]
    return loop[keep]


def _loops(field: np.ndarray) -> list[np.ndarray]:
    """field > 0 인 곳의 윤곽들(단위 좌표). 아주 작은 조각은 뺀다."""
    from contourpy import contour_generator

    padded = np.pad(field, 1, constant_values=-1.0)
    out = []
    for line in contour_generator(z=padded).lines(0.0):
        line = np.asarray(line) - 1
        if len(line) < 8 or abs(np.sum(line[:-1, 0] * line[1:, 1] - line[1:, 0] * line[:-1, 1])) / 2 < 14:
            continue
        out.append((simplify(line, 0.45)[:-1] + 0.5 - GRID / 2) / (GRID / 2 * 0.94))
    return out


def mesh(verts: np.ndarray, faces: np.ndarray, yaw: float = 20.0, pitch: float = 16.0, steps: int = 6) -> list[Piece]:
    """굽은 모양: 바깥 윤곽(가장 어두운 색) 위에 밝은 단계를 차례로 얹는다."""
    from scipy import ndimage

    v = np.asarray(verts, np.float64)
    v = (v - (v.min(axis=0) + v.max(axis=0)) / 2) @ view(yaw, pitch).T
    v = v / np.abs(v[:, :2]).max()
    solid, tone = _raster(v, np.asarray(faces))
    edge = (ndimage.gaussian_filter(solid.astype(np.float64), 1.0) - 0.5) * 2
    low, high = np.quantile(tone[solid], [0.02, 0.98])
    if high - low < 0.05:
        return [Piece(_loops(edge), 0.6, True)]
    cuts = np.linspace(low, high, steps + 1)
    out = [Piece(_loops(edge), float(cuts[0] + cuts[1]) / 2, True)]
    for i in range(1, steps):
        loops = _loops(np.minimum((tone - cuts[i]) * 8, edge))
        if loops:
            out.append(Piece(loops, float(cuts[i] + cuts[i + 1]) / 2))
    return out


def structure(built, yaw: float = 20.0, pitch: float = 16.0) -> list[Piece]:
    """카이랄 구조를 만든 결과(Built)의 주 부분을 그린다."""
    _, verts, faces = next(p for p in built.parts if p[0] == "main")
    return mesh(verts, faces, yaw, pitch)


def path_d(loops: list[np.ndarray], x: float, y: float, r: float) -> str:
    """단위 윤곽 → 캔버스 좌표 패스."""
    out = []
    for loop in loops:
        pts = loop * r + [x, y]
        out.append("M" + " L".join(f"{a:.1f} {b:.1f}" for a, b in pts) + " Z")
    return " ".join(out)


def ramp(color: str, tone: float) -> str:
    """바탕 색에서 어두운 · 밝은 색. tone 0.55 가 바탕 색."""
    base = np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)], np.float64)
    if tone < 0.55:
        mixed = base * (0.42 + 0.58 * tone / 0.55)
    else:
        mixed = base + (255 - base) * min(1.0, (tone - 0.55) / 0.45) * 0.72
    return "#" + "".join(f"{int(round(np.clip(c, 0, 255))):02x}" for c in mixed)
