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


def _cover(p: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """삼각형들(화면 좌표 p, 꼭짓점 깊이 z)이 덮는 칸마다 가장 앞 삼각형의 번호(-1 = 없음)와 깊이. 칸 가운데가 안에 드는지 정확히 본다."""
    owner = np.full(GRID * GRID, -1, np.int64)
    depth = np.full(GRID * GRID, -np.inf)
    (ax, ay), (bx, by), (cx, cy) = ((p[:, k, 0], p[:, k, 1]) for k in range(3))
    det = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    x0, y0 = (np.clip(np.ceil(p[..., k].min(axis=1) - 0.5), 0, GRID).astype(np.int64) for k in (0, 1))
    x1, y1 = (np.clip(np.floor(p[..., k].max(axis=1) - 0.5), -1, GRID - 1).astype(np.int64) for k in (0, 1))
    wide, high = np.maximum(x1 - x0 + 1, 0), np.maximum(y1 - y0 + 1, 0)
    cells = np.where(np.abs(det) > 1e-9, wide * high, 0)
    some = np.flatnonzero(cells)
    for group in np.split(some, np.flatnonzero(np.diff(np.cumsum(cells[some]) // 2_000_000)) + 1):  # 메모리를 한꺼번에 쓰지 않게 나눠서
        if not len(group):
            continue
        who = np.repeat(group, cells[group])
        k = np.arange(len(who)) - np.repeat(np.cumsum(cells[group]) - cells[group], cells[group])
        ix, iy = x0[who] + k % wide[who], y0[who] + k // wide[who]
        u, v = ix + 0.5 - ax[who], iy + 0.5 - ay[who]
        s = (u * (cy - ay)[who] - v * (cx - ax)[who]) / det[who]
        t = (v * (bx - ax)[who] - u * (by - ay)[who]) / det[who]
        inside = (s >= -1e-6) & (t >= -1e-6) & (s + t <= 1 + 1e-6)
        who, at, s, t = who[inside], (iy * GRID + ix)[inside], s[inside], t[inside]
        far = z[who, 0] + s * (z[who, 1] - z[who, 0]) + t * (z[who, 2] - z[who, 0])
        order = np.argsort(far, kind="stable")
        best = np.full(GRID * GRID, -1, np.int64)
        best[at[order]] = order
        hit = np.flatnonzero(best >= 0)
        hit = hit[far[best[hit]] > depth[hit]]
        owner[hit], depth[hit] = who[best[hit]], far[best[hit]]
    return owner.reshape(GRID, GRID), depth.reshape(GRID, GRID)


def _shade(solid: np.ndarray, depth: np.ndarray, slope: np.ndarray) -> np.ndarray:
    """움푹한 곳의 그늘(0 ~ 0.75). 둘레가 이 점의 접평면보다 앞으로 나와 있는 만큼만 어둡게 한다(기운 면이나 볼록한 면은 그늘이 없다)."""
    from scipy import ndimage

    inside = solid.astype(np.float64)
    y, x = np.mgrid[:GRID, :GRID].astype(np.float64)
    out = np.zeros_like(depth)
    for sigma in (6, 16):
        blur = [ndimage.gaussian_filter(v * inside, sigma, truncate=2.5) for v in (np.ones_like(x), depth, x, y)]
        weight = np.maximum(blur[0], 1e-6)
        plane = depth + slope[0] * (blur[2] / weight - x) + slope[1] * (blur[3] / weight - y)
        out += (blur[1] / weight - plane) / 2
    return np.where(solid, np.clip(out * 3.4, 0, 0.75), 0)


def _raster(verts: np.ndarray, faces: np.ndarray, who: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """삼각형들을 화면 격자에 찍어 (보이는 곳, 밝기, 누구의 면인지, 깊이)."""
    from scipy import ndimage

    tri = verts[faces]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(normal, axis=1)
    keep = (size > 1e-12) & (normal[:, 2] > 0)  # 닫힌 모양이라 앞을 보는 면만 보인다
    who = (np.zeros(len(faces), np.int64) if who is None else who)[keep]
    tri, normal = tri[keep], normal[keep] / size[keep, None]
    scale = GRID / 2 * 0.94
    ahead = who[:, None] * 1e-6  # 두 부품의 면이 똑같은 자리면 늘 뒤에 적힌 부품이 앞(경계가 톱니처럼 되지 않게)
    owner, depth = _cover(tri[..., :2] * [scale, -scale] + GRID / 2, tri[..., 2] + ahead)
    solid = owner >= 0
    if not solid.any():
        return solid, np.zeros_like(depth), np.zeros_like(owner), depth
    near = ndimage.distance_transform_edt(~solid, return_distances=False, return_indices=True)
    owner, depth = owner[near[0], near[1]], depth[near[0], near[1]]
    n, part = normal[owner], who[owner]
    steep = np.maximum(n[..., 2], 0.12) * scale
    tone = np.clip(_tone(n) * (1 - _shade(solid, depth, np.stack([-n[..., 0], n[..., 1]]) / steep)), 0, 1)
    soft = np.zeros_like(tone)
    for k in np.unique(part[solid]):  # 부품 경계를 넘어 색이 번지지 않게 부품마다 따로 부드럽게
        mine = ((part == k) & solid).astype(np.float64)
        weight = ndimage.gaussian_filter(mine, 1.2)
        soft += np.where(mine > 0, ndimage.gaussian_filter(tone * mine, 1.2) / np.maximum(weight, 1e-9), 0)
    if len(np.unique(part[solid])) == 1:  # 한 부품뿐이면 둘레 밖도 이어 둔다(윤곽에서 밝기가 끊기지 않게)
        soft = ndimage.gaussian_filter(tone, 1.2)
    return solid, soft, part, depth


def simplify(loop: np.ndarray, tolerance: float) -> np.ndarray:
    """윤곽선 점 줄이기(Douglas–Peucker). 닫힌 선은 가장 먼 두 점에서 나눈다."""
    if len(loop) < 6:
        return loop
    far = int(np.argmax(((loop - loop[0]) ** 2).sum(axis=1)))
    keep = np.unique([0, far, len(loop) - 1])
    while True:  # 모든 구간을 한꺼번에: 구간마다 가장 벗어난 점이 허용 폭을 넘으면 남긴다
        span = np.diff(keep)
        owner = np.repeat(np.arange(len(span)), span)
        a, d = loop[keep[:-1]][owner], np.diff(loop[keep], axis=0)
        length = np.hypot(d[:, 0], d[:, 1])
        rel = loop[:-1] - a
        flat = length[owner] > 1e-12
        dist = np.where(flat, np.abs(rel[:, 0] * d[owner, 1] - rel[:, 1] * d[owner, 0]) / np.where(flat, length[owner], 1), np.hypot(rel[:, 0], rel[:, 1]))
        top = np.maximum.reduceat(dist, keep[:-1])
        order = np.lexsort((dist, owner))
        worst = order[np.cumsum(span) - 1]
        more = worst[top > tolerance]
        if not len(more):
            return loop[keep]
        keep = np.union1d(keep, more)


def _loops(field: np.ndarray, shift: tuple[int, int] = (0, 0)) -> list[np.ndarray]:
    """field > 0 인 곳의 윤곽들(단위 좌표). 아주 작은 조각은 뺀다."""
    from contourpy import contour_generator

    padded = np.pad(field, 1, constant_values=-1.0)
    out = []
    for line in contour_generator(z=padded).lines(0.0):
        line = np.asarray(line) - 1
        if len(line) < 8 or abs(np.sum(line[:-1, 0] * line[1:, 1] - line[1:, 0] * line[:-1, 1])) / 2 < 14:
            continue
        out.append((simplify(line, 0.45)[:-1] + shift + 0.5 - GRID / 2) / (GRID / 2 * 0.94))
    return out


def mesh(verts: np.ndarray, faces: np.ndarray, yaw: float = 20.0, pitch: float = 16.0, steps: int = 6) -> list[Piece]:
    """굽은 모양: 바깥 윤곽(가장 어두운 색) 위에 밝은 단계를 차례로 얹는다."""
    from scipy import ndimage

    v = np.asarray(verts, np.float64)
    v = (v - (v.min(axis=0) + v.max(axis=0)) / 2) @ view(yaw, pitch).T
    v = v / np.abs(v[:, :2]).max()
    solid, tone, _, _ = _raster(v, np.asarray(faces))
    return _bands(solid, tone, steps)


def _cuts(values: np.ndarray, low: float, high: float, steps: int) -> np.ndarray:
    """밝기 단계의 경계. 평평한 면은 밝기가 한 값에 몰리므로, 경계를 둘레에서 가장 한산한 곳으로 옮겨 면이 얼룩지지 않게 한다."""
    cuts = np.linspace(low, high, steps + 1)
    count, edges = np.histogram(values, bins=240, range=(low, high))
    busy = np.convolve(count, np.ones(7) / 7, mode="same")
    at = (edges[:-1] + edges[1:]) / 2
    reach = 0.4 * (high - low) / steps
    for i in range(1, steps):
        near = np.flatnonzero(np.abs(at - cuts[i]) <= reach)
        quiet = near[busy[near] <= busy[near].min() + 1e-9]
        cuts[i] = at[quiet[np.argmin(np.abs(at[quiet] - cuts[i]))]]
    return cuts


def _bands(solid: np.ndarray, tone: np.ndarray, steps: int, even: bool = True) -> list[Piece]:
    """보이는 곳을 밝기 단계로 나눈 조각들(첫 조각이 바깥 윤곽 전체). even = 경계를 같은 간격으로."""
    from scipy import ndimage

    rows, cols = np.flatnonzero(solid.any(axis=1)), np.flatnonzero(solid.any(axis=0))
    y0, x0 = max(0, rows[0] - 4), max(0, cols[0] - 4)
    solid, tone = solid[y0:rows[-1] + 5, x0:cols[-1] + 5], tone[y0:rows[-1] + 5, x0:cols[-1] + 5]  # 있는 곳만 셈
    edge = (ndimage.gaussian_filter(solid.astype(np.float64), 1.0) - 0.5) * 2
    low, high = np.quantile(tone[solid], [0.02, 0.98])
    if not (outer := _loops(edge, (x0, y0))):
        return []
    if high - low < 0.05:
        return [Piece(outer, 0.6 if even else float(np.median(tone[solid])), True)]
    cuts = np.linspace(low, high, steps + 1) if even else _cuts(tone[solid], low, high, steps)
    out = [Piece(outer, float(cuts[0] + cuts[1]) / 2, True)]
    for i in range(1, steps):
        loops = _loops(np.minimum((tone - cuts[i]) * 8, edge), (x0, y0))
        if loops:
            out.append(Piece(loops, float(cuts[i] + cuts[i + 1]) / 2))
    return out


@dataclass
class PartPicture:
    """조립 구조에서 부품 하나가 보이는 모습."""

    role: str
    look: dict
    pieces: list[Piece]


def assembly(built, frame: tuple[np.ndarray, float] | None = None, yaw: float = 28.0, pitch: float = 22.0) -> list[PartPicture]:
    """부품마다 자기 색으로. 불투명한 것을 먼저 함께 그려 가려진 곳을 빼고, 투명한 부품은 그 위에 하나씩 얹는다.
    frame = (가운데, 반폭): 단계마다 같은 축척으로 그릴 때. 없으면 자기 크기에 맞춘다."""
    rot = view(yaw, pitch)
    if frame is None:
        frame = frame_of(built, yaw, pitch)
    center, half = frame
    placed = [(role, built.look(role), (verts - center) @ rot.T / half, faces) for role, verts, faces in built.parts]
    out: list[PartPicture] = []
    solid_parts = [p for p in placed if p[1]["opacity"] >= 0.85]
    front = np.full((GRID, GRID), -np.inf)  # 불투명한 부품들의 가장 앞 깊이
    if solid_parts:
        shift = np.cumsum([0, *[len(p[2]) for p in solid_parts]])
        verts = np.concatenate([p[2] for p in solid_parts])
        faces = np.concatenate([p[3] + shift[k] for k, p in enumerate(solid_parts)])
        who = np.concatenate([np.full(len(p[3]), k + 1) for k, p in enumerate(solid_parts)])
        solid, tone, part, near = _raster(verts, faces, who)
        front[solid] = near[solid]
        depth = [float(np.mean(p[2][:, 2])) for p in solid_parts]
        for k in np.argsort(depth, kind="stable"):
            mine = solid & (part == k + 1)
            if mine.sum() >= 14 and (pieces := _bands(mine, tone, 5, even=False)):
                out.append(PartPicture(solid_parts[k][0], solid_parts[k][1], pieces))
    for role, look, verts, faces in placed:
        if look["opacity"] < 0.85:
            solid, tone, _, near = _raster(verts, faces)
            solid = solid & (near > front - 0.015)  # 앞에 불투명한 부품이 있으면 가려진다
            if solid.sum() >= 14 and (pieces := _bands(solid, tone, 3, even=False)):
                out.append(PartPicture(role, look, pieces))
    return out


def frame_of(built, yaw: float = 28.0, pitch: float = 22.0) -> tuple[np.ndarray, float]:
    """정면에서 본 가운데와 반폭."""
    rot = view(yaw, pitch)
    flat = np.concatenate([verts for _, verts, _ in built.parts]) @ rot.T
    lo, hi = flat.min(axis=0), flat.max(axis=0)
    return rot.T @ ((lo + hi) / 2), float((hi - lo)[:2].max() / 2)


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
