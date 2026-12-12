"""카이랄 구조 설정 → 삼각형 메시 · 계산용 위치 · 파생값 · 알림.

- 길이 단위는 nm(장면 1 단위 = 1 nm).
- 오른손(양의 헬리시티) 모양만 만들고, 왼손은 거울 반사로 만든다. 그래서 두 모양은 정확히 거울상이다.
  나선 · 막대 · 메타물질 · 헬리코이드는 z → −z, 원편광은 진행 방향(+Z)을 지키려고 y → −y 로 반사한다.
- 알림(issues)은 {level, code, params}. error 는 모양이 물리적으로 겹치는 경우, warning 은 근사 · 대칭 문제.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from app.chiral import schemas as s
from app.render import geometry as g

HC_EV_NM = 1239.841984  # 광자 에너지 E[eV] = hc / λ[nm]
C_M_S = 299_792_458.0
TRIANGLE_LIMIT = 2_000_000

ROLES: dict[str, dict] = {
    "main": {"color": None, "opacity": 1.0},
    "scaffold": {"color": "#d8c99b", "opacity": 0.35},
    "substrate": {"color": "#a9bccf", "opacity": 0.45},
    "molecule": {"color": "#6fcf97", "opacity": 1.0},
    "probe": {"color": "#8d949e", "opacity": 1.0},
    "axis": {"color": "#8892a0", "opacity": 0.9},
    "spin": {"color": "#5ac8fa", "opacity": 1.0},
    "glass": {"color": "#eef6ff", "opacity": 0.28},
}
SILICA_IOR = 1.45  # 비정질 실리카(가시광) 굴절률


@dataclass
class Built:
    """만든 결과. parts 는 (역할, 꼭짓점 (n,3), 삼각형 (m,3))."""

    parts: list[tuple[str, np.ndarray, np.ndarray]] = field(default_factory=list)
    issues: list[dict] = field(default_factory=list)
    derived: list[dict] = field(default_factory=list)
    physics: dict = field(default_factory=dict)
    measured_handedness: str | None = None
    method: str = ""
    looks: dict[str, dict] = field(default_factory=dict)  # 부품 조립 구조의 부품마다 색 · 마감(역할 이름이 열쇠)

    def look(self, role: str) -> dict:
        """역할의 색 · 불투명도 · (부품이면) 이름 · 마감 · 금속."""
        return self.looks.get(role) or ROLES[role]

    def add(self, role: str, mesh) -> None:
        verts, faces = mesh[0], mesh[1]
        if len(faces):
            self.parts.append((role, np.asarray(verts, np.float64), np.asarray(faces, np.int64)))

    def issue(self, level: str, code: str, **params) -> None:
        self.issues.append({"level": level, "code": code, "params": {k: _plain(v) for k, v in params.items()}})

    def value(self, name: str, value: float, unit: str | None) -> None:
        self.derived.append({"name": name, "value": _plain(value), "unit": unit})

    def bounds(self) -> list[float] | None:
        if not self.parts:
            return None
        verts = np.concatenate([p[1] for p in self.parts])
        lo, hi = verts.min(axis=0), verts.max(axis=0)
        return [float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1]), float(lo[2]), float(hi[2])]

    def triangles(self) -> int:
        return int(sum(len(p[2]) for p in self.parts))


def _plain(v):
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, float):
        return round(v, 6)
    return v


# ---------- 메시 도우미 ----------

def _rotate(verts: np.ndarray, direction: np.ndarray) -> np.ndarray:
    """+Y 를 direction 으로 돌린다."""
    d = np.asarray(direction, np.float64)
    return verts @ g._rotation_from_up(d / np.linalg.norm(d)).T


def capsule(center, direction, length: float, radius: float, sides: int = 24, rings: int = 12) -> tuple[np.ndarray, np.ndarray]:
    """양 끝이 반구인 막대. length 는 끝에서 끝까지 길이(2·radius 이상)."""
    half = max(length / 2 - radius, 0.0)
    rows = []
    for a in np.linspace(-math.pi / 2, 0, rings // 2 + 1):
        rows.append((radius * math.cos(a), radius * math.sin(a) - half))
    for a in np.linspace(0, math.pi / 2, rings // 2 + 1):
        rows.append((radius * math.cos(a), radius * math.sin(a) + half))
    angles = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    verts = np.array([[r * math.cos(t), y, -r * math.sin(t)] for r, y in rows for t in angles])
    faces = []
    for i in range(len(rows) - 1):
        a, b = i * sides, (i + 1) * sides
        for k in range(sides):
            k2 = (k + 1) % sides
            faces += [[a + k, a + k2, b + k2], [a + k, b + k2, b + k]]
    return _rotate(verts, direction) + np.asarray(center, np.float64), np.asarray(faces, np.int64)


def cylinder(p0, p1, radius: float, sides: int = 32) -> tuple[np.ndarray, np.ndarray]:
    """닫힌 원기둥(p0 → p1)."""
    p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
    axis = p1 - p0
    height = float(np.linalg.norm(axis))
    angles = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    ring = np.column_stack([radius * np.cos(angles), np.zeros(sides), -radius * np.sin(angles)])
    verts = np.vstack([ring, ring + [0, height, 0], [[0, 0, 0]], [[0, height, 0]]])
    bottom, top = 2 * sides, 2 * sides + 1
    faces = []
    for k in range(sides):
        k2 = (k + 1) % sides
        faces += [[k, k2, sides + k2], [k, sides + k2, sides + k], [bottom, k2, k], [top, sides + k, sides + k2]]
    return _rotate(verts, axis) + p0, np.asarray(faces, np.int64)


def bar(p0, p1, width: float, thickness: float) -> tuple[np.ndarray, np.ndarray]:
    """XZ 평면의 막대(직육면체): p0 → p1, 양 끝을 width/2 씩 늘려 이음매가 겹치게, 두께는 +Y 로 0 ~ thickness."""
    p0, p1 = np.asarray(p0, np.float64), np.asarray(p1, np.float64)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    u = d / length
    n = np.array([-u[2], 0.0, u[0]])
    verts, faces, _ = g.box([length + width, thickness, width])
    local = verts[:, 0:1] * u + verts[:, 1:2] * np.array([0.0, 1.0, 0.0]) + verts[:, 2:3] * n
    return local + (p0 + p1) / 2 + np.array([0.0, thickness / 2, 0.0]), faces


def cone_between(base, apex, radius: float, sides: int = 24) -> tuple[np.ndarray, np.ndarray]:
    """밑면 중심 base, 꼭짓점 apex 인 원뿔(밑면 닫힘)."""
    base, apex = np.asarray(base, np.float64), np.asarray(apex, np.float64)
    height = float(np.linalg.norm(apex - base))
    angles = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    ring = np.column_stack([radius * np.cos(angles), np.zeros(sides), -radius * np.sin(angles)])
    verts = np.vstack([ring, [[0, height, 0]], [[0, 0, 0]]])
    tip, center = sides, sides + 1
    faces = [[k, (k + 1) % sides, tip] for k in range(sides)] + [[center, (k + 1) % sides, k] for k in range(sides)]
    return _rotate(verts, apex - base) + base, np.asarray(faces, np.int64)


def arrow(start, end, shaft_radius: float, head_length: float, head_radius: float) -> list[tuple[np.ndarray, np.ndarray]]:
    """화살표 = 원기둥 + 원뿔."""
    start, end = np.asarray(start, np.float64), np.asarray(end, np.float64)
    length = float(np.linalg.norm(end - start))
    if length < 1e-12:
        return []
    u = (end - start) / length
    head = min(head_length, length * 0.6)
    neck = end - u * head
    parts = [cone_between(neck, end, head_radius, 16)]
    if length - head > 1e-9:
        parts.insert(0, cylinder(start, neck, shaft_radius, 12))
    return parts


def merge(meshes) -> tuple[np.ndarray, np.ndarray]:
    verts, faces = g.merge([(m[0], m[1], np.zeros(len(m[0]), np.int64)) for m in meshes if len(m[1])])[:2]
    return verts, faces


def reflect(built: Built, axis: int) -> None:
    """거울 반사(좌표 한 축의 부호) + 삼각형 감김 뒤집기 + 계산용 위치도 같이."""
    flipped = []
    for role, verts, faces in built.parts:
        v = verts.copy()
        v[:, axis] *= -1
        flipped.append((role, v, faces[:, ::-1].copy()))
    built.parts = flipped
    for item in built.physics.values():
        for key in ("centers", "directions"):
            if key in item:
                arr = np.asarray(item[key], np.float64).copy()
                arr[:, axis] *= -1
                item[key] = arr


def measured_handedness(points: np.ndarray, axis: int = 1) -> str | None:
    """점들이 축 둘레로 감기는 방향: 축 둘레 각운동량과 오르는 방향의 부호가 같으면 오른손(화면 measuredHandedness 와 같은 식)."""
    p = np.asarray(points, np.float64)
    if len(p) < 2:
        return None
    a, b = {0: (1, 2), 1: (2, 0), 2: (0, 1)}[axis]  # 축 둘레 각운동량 = p_a · dp_b − p_b · dp_a
    turn = float(np.sum(p[:-1, a] * np.diff(p[:, b]) - p[:-1, b] * np.diff(p[:, a])))
    rise = float(np.sum(np.diff(p[:, axis])))
    if abs(turn) < 1e-12 or abs(rise) < 1e-12:
        return None
    return "right" if (turn > 0) == (rise > 0) else "left"


def _flat(points: np.ndarray) -> bool:
    """점들이 한 평면(또는 한 직선) 위에 있으면 그 평면이 거울면이라 배열은 카이랄이 아니다."""
    p = np.asarray(points, np.float64)
    if len(p) < 4:
        return True
    centered = p - p.mean(axis=0)
    sv = np.linalg.svd(centered, compute_uv=False)
    return sv[-1] <= 1e-9 * max(sv[0], 1e-30)


def _min_distance(points: np.ndarray) -> float:
    p = np.asarray(points, np.float64)
    diff = p[:, None, :] - p[None, :, :]
    dist = np.sqrt((diff ** 2).sum(-1))
    dist[np.diag_indices(len(p))] = np.inf
    return float(dist.min())


# ---------- 모양마다 ----------

def particle_helix(c: s.ParticleHelix) -> Built:
    b = Built(method="sphere centres on a helix: angle_i = 2π·turns·i/(count−1), y = angle/2π·pitch − height/2")
    t = np.linspace(0, 2 * math.pi * c.turns, c.count)
    height = c.turns * c.pitch
    centers = np.column_stack([c.helix_radius * np.cos(t), c.pitch * t / (2 * math.pi) - height / 2, -c.helix_radius * np.sin(t)])
    radius = c.particle_diameter / 2
    level = 3 if c.count <= 60 else 2
    sphere_mesh = g.spheres(centers, radius, level)
    b.add("main", sphere_mesh)
    if c.scaffold_diameter > 0:
        reach = height / 2 + radius
        b.add("scaffold", cylinder([0, -reach, 0], [0, reach, 0], c.scaffold_diameter / 2, 48))
    nearest = _min_distance(centers)
    gap = nearest - c.particle_diameter
    step = 360.0 * c.turns / (c.count - 1)
    b.value("height", height, "nm")
    b.value("angle_step", step, "deg")
    b.value("rise_step", height / (c.count - 1), "nm")
    b.value("nearest_centre_distance", nearest, "nm")
    b.value("nearest_gap", gap, "nm")
    if gap <= 0:
        b.issue("error", "chiral_particles_overlap", gap=gap)
    elif gap < radius:
        b.issue("warning", "chiral_particles_close", gap=gap, radius=radius)
    inner = c.helix_radius - radius
    if c.scaffold_diameter > 0 and inner < c.scaffold_diameter / 2:
        b.issue("warning", "chiral_particles_inside_scaffold", inner=inner, scaffold_radius=c.scaffold_diameter / 2)
    if _flat(centers):
        b.issue("warning", "chiral_flat_arrangement")
    b.physics["spheres"] = {"centers": centers, "radius": radius, "material": c.material}
    b.measured_handedness = measured_handedness(centers) if not _flat(centers) else None
    return b


FACE_FRAMES = [
    ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
    ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    ((0, 0, 1), (0, 1, 0), (-1, 0, 0)),
    ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
]
ARM_SEGMENTS = 16
CENTRE_OVERLAP = 0.12
SHELL_ROUND = 0.6  # 둥근 껍질의 모서리 반지름 비율(1 이면 공)
GAP_TIP = 0.6  # 틈 폭: 모서리 쪽 끝 gap_width, 가운데 쪽 끝 gap_width·0.6 — 가운데에서 네 틈이 만나는 곳이 뭉개지지 않게


def _segment_distance(points: np.ndarray, polyline: np.ndarray, with_position: bool = False):
    """점들(…,2)에서 꺾은선까지 가장 짧은 거리. with_position 이면 가장 가까운 자리(선 처음 0 → 끝 1)도."""
    a, bb = polyline[:-1], polyline[1:]
    ab = bb - a
    ap = points[..., None, :] - a
    t = np.clip((ap * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-30), 0, 1)
    closest = a + t[..., None] * ab
    dist = np.sqrt(((points[..., None, :] - closest) ** 2).sum(-1))
    if not with_position:
        return dist.min(-1)
    best = dist.argmin(-1)
    position = (best + np.take_along_axis(t, best[..., None], -1)[..., 0]) / len(a)
    return dist.min(-1), position


def _rounded_box_sdf(p: np.ndarray, a: float, rc: float) -> np.ndarray:
    """모서리 반지름 rc 인 정육면체(반 변 a)까지의 부호 거리(안쪽 음수)."""
    q = np.abs(p) - (a - rc)
    return np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(axis=-1), 0) - rc


def helicoid_arms(c: s.Helicoid) -> list[np.ndarray]:
    """면 좌표(반 변 = 1)에서 틈 중심선 4개(바람개비).

    k 번째 선 = t·d_k + offset·d_(k+1), t = −offset → 끝(d_k = k·90° 방향). 가운데에서 offset 만큼 비켜 지나가
    이웃 선과 이어진다. twist 는 t 를 따라 0 → twist 로 돌려 휘게 한다.
    끝: reach ≥ 1 이면 모서리 띠(깊이만큼) 앞에서 멈추고 모서리 너머는 edge_slots 가 잇는다. 아니면 t = reach.
    """
    o = c.offset
    end = _arm_end(c)
    t = np.linspace(-o - CENTRE_OVERLAP, end, ARM_SEGMENTS + 1)  # 가운데에서 이웃 틈을 조금 넘어가 작은 돌기가 남지 않게
    turn = math.radians(c.twist) * np.clip(t + o, 0, None) / (1 + o)
    arms = []
    for k in range(4):
        d = np.array([math.cos(k * math.pi / 2), math.sin(k * math.pi / 2)])
        perp = np.array([-d[1], d[0]])
        pts = t[:, None] * d + o * perp
        cos, sin = np.cos(turn), np.sin(turn)
        arms.append(np.column_stack([pts[:, 0] * cos - pts[:, 1] * sin, pts[:, 0] * sin + pts[:, 1] * cos]))
    return arms


def _arm_end(c: s.Helicoid) -> float:
    """틈 중심선 끝(반 변 단위): 모서리를 넘으면 모서리 띠 시작(1 − 깊이/반 변)까지."""
    band = 1 - c.gap_depth / (c.edge / 2)
    return min(c.reach, band) if c.reach < 1 else max(band, 0.05)


def _face_groove(c: s.Helicoid, coords: np.ndarray, a: float) -> np.ndarray:
    """+Z 면 하나의 틈 부호 거리(격자 전체, 면에서 먼 곳은 무한대). 다른 면은 이 배열을 돌려서 얻는다.

    면 틈: 중심선에서 폭/2 이내이면서 면에서 깊이 이내(깊이 h 층은 −tilt·h/a 만큼 돌려 잼).
    모서리 틈(reach ≥ 1): 면 틈이 모서리 띠에 닿는 자리(가로 y1)와, 432 대칭(모서리 가운데 2회 축)으로 옆면 틈이
    닿는 자리(−y1)를 모서리를 돌아가며 비스듬히 잇는다 → 논문의 '모서리마다 기울어진 틈'.
    """
    n1 = len(coords)
    groove = np.full((n1, n1, n1), np.inf)
    h_axis = a - coords
    layers = np.nonzero((h_axis > -c.gap_width) & (h_axis < c.gap_depth + c.gap_width))[0]
    if not len(layers):
        return groove
    arms = [arm * a for arm in helicoid_arms(c)]
    tilt = math.radians(c.tilt)
    U, V = np.meshgrid(coords, coords, indexing="ij")
    u, v = U.ravel(), V.ravel()
    for iz in layers:
        h = h_axis[iz]
        angle = -tilt * max(h, 0.0) / a
        uv = np.column_stack([u * math.cos(angle) - v * math.sin(angle), u * math.sin(angle) + v * math.cos(angle)])
        cut = []
        for arm in arms:
            dist, position = _segment_distance(uv, arm, with_position=True)
            cut.append(dist - _half_width(c, position))
        groove[:, :, iz] = np.maximum(np.min(np.stack(cut), axis=0), h - c.gap_depth).reshape(n1, n1)
    if c.reach >= 1:
        groove = np.minimum(groove, _edge_slots(c, coords, a, arms))
    return groove


def _half_width(c: s.Helicoid, position):
    """틈 중심선 위 자리(가운데 쪽 0 → 모서리 쪽 1)에 따른 반폭: 가운데는 좁고 모서리 쪽은 gap_width."""
    u = np.clip(np.asarray(position, np.float64), 0, 1)
    return c.gap_width / 2 * (GAP_TIP + (1 - GAP_TIP) * u)


def _edge_slots(c: s.Helicoid, coords: np.ndarray, a: float, arms: list[np.ndarray]) -> np.ndarray:
    """+Z 면의 네 모서리를 건너는 비스듬한 틈(부호 거리). 모서리 띠 = 두 면에서 깊이 이내인 곳."""
    d = c.gap_depth
    inner = a - d
    X, Y, Z = np.meshgrid(coords, coords, coords, indexing="ij")
    out = np.full(X.shape, np.inf)
    for k, arm in enumerate(arms):
        # 이 팔이 향하는 모서리 쪽을 +x 로 돌려 놓고 잰다(면 회전 k·90°)
        ang = -k * math.pi / 2
        x = X * math.cos(ang) - Y * math.sin(ang)
        y = X * math.sin(ang) + Y * math.cos(ang)

        ay = arm[:, 0] * math.sin(ang) + arm[:, 1] * math.cos(ang)
        y1 = float(ay[-1])  # 팔 끝(모서리 띠 시작)의 가로 자리
        phi = np.arctan2(np.maximum(x - inner, 0), np.maximum(Z - inner, 1e-9))  # 0 = 윗면 쪽, π/2 = 옆면 쪽
        centre = y1 + (-y1 - y1) * phi / (math.pi / 2)
        slot = np.maximum.reduce([np.abs(y - centre) - c.gap_width / 2, inner - x, inner - Z])
        out = np.minimum(out, slot)
    return out


def helicoid_sdf(c: s.Helicoid, n: int, margin: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """헬리코이드 부호 거리(격자 [ix, iy, iz], 안쪽 음수): 둥근 정육면체에서 면마다 틈 4개를 뺀다.

    틈 = 중심선에서 폭/2 이내이면서 면에서 깊이 이내. 깊이 h 인 층은 면 좌표를 −tilt·h/a 만큼 돌려서 거리를 잰다
    → 틈이 안쪽으로 갈수록 돌아간다. reach > 1 이면 중심선이 면 밖(모서리 너머)까지 이어져 모서리를 깎는다.
    격자가 원점 대칭이라, +Z 면의 틈 배열을 정육면체 회전(부호 있는 축 바꾸기)으로 옮기면 나머지 다섯 면이 정확히 나온다.
    """
    a = c.edge / 2
    rc = min(c.corner_radius, 0.95 * a)
    span = a * 1.04 + margin
    coords = np.linspace(-span, span, n + 1)
    X, Y, Z = np.meshgrid(coords, coords, coords, indexing="ij")
    body = _rounded_box_sdf(np.stack([X, Y, Z], axis=-1), a, rc)
    base = _face_groove(c, coords, a)
    index = np.indices(base.shape)
    last = n
    groove = np.full(base.shape, np.inf)
    for frame in FACE_FRAMES:
        rows = np.asarray(frame, np.int64)  # q = M p, M 의 행 = e1, e2, n
        q = []
        for r in range(3):
            axis = int(np.nonzero(rows[r])[0][0])
            q.append(index[axis] if rows[r][axis] > 0 else last - index[axis])
        groove = np.minimum(groove, base[q[0], q[1], q[2]])
    return np.maximum(body, -groove), coords


def helicoid(c: s.Helicoid) -> Built:
    b = Built(method=(
        "signed distance field on a cubic grid: rounded cube minus 4 pinwheel grooves per face "
        "(centre line k = t·d_k + offset·d_(k+1), width narrowing to 60 % at the centre, bent by twist, turned by −tilt·depth/a), "
        "slanted edge grooves joining the groove ends of neighbouring faces (Ha et al., JACS 2024, Figure 1), "
        "faces placed by proper rotations only (point group O); surface by VTK flying edges + Taubin smoothing; "
        "silica shell (if set): rounded = rounded cube of half edge a+thickness (corner radius 0.6·(a+thickness)), conformal = level set at +thickness of the same field; glass IOR 1.45; "
        "hollow core = shell outer surface + particle surface with reversed normals (the mould after metal etching)"
    ))
    import pyvista as pv

    a = c.edge / 2
    if c.corner_radius > 0.95 * a:
        b.issue("warning", "chiral_corner_clamped", used=0.95 * a)
    n = c.resolution
    margin = c.shell_thickness * 1.15 + 2.0 if c.shell_thickness > 0 else 0.0
    values, coords = helicoid_sdf(c, n, margin)
    half_span = float(-coords[0])
    spacing = float(coords[1] - coords[0])
    grid = pv.ImageData(dimensions=(n + 1, n + 1, n + 1), spacing=(spacing,) * 3, origin=(float(coords[0]),) * 3)
    grid.point_data["sdf"] = values.ravel(order="F")
    surface = grid.contour([0.0], scalars="sdf", method="flying_edges").triangulate().clean()
    surface = surface.smooth_taubin(n_iter=15, pass_band=0.1)
    verts = np.asarray(surface.points, np.float64)
    faces = np.asarray(surface.faces).reshape(-1, 4)[:, 1:].astype(np.int64)
    v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    volume = float(np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum() / 6)
    if volume < 0:
        faces = faces[:, ::-1].copy()
        volume = -volume
    area = float(np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1).sum() / 2)
    hollow = c.core == "hollow" and c.shell_thickness > 0
    if c.core == "hollow" and not hollow:
        b.issue("error", "chiral_hollow_needs_shell")
    if not hollow:
        b.add("main", (verts, faces))
    if c.shell_thickness > 0:
        if c.shell_shape == "rounded":
            # 바깥면: 반 변 a+두께, 모서리 반지름 (a+두께)·SHELL_ROUND 인 둥근 정육면체(구에 가까움)
            X, Y, Z = np.meshgrid(coords, coords, coords, indexing="ij")
            outer = c.edge / 2 + c.shell_thickness
            grid.point_data["shell"] = _rounded_box_sdf(np.stack([X, Y, Z], axis=-1), outer, outer * SHELL_ROUND).ravel(order="F")
            shell = grid.contour([0.0], scalars="shell", method="flying_edges").triangulate().clean()
        else:
            shell = grid.contour([c.shell_thickness], scalars="sdf", method="flying_edges").triangulate().clean()
        shell = shell.smooth_taubin(n_iter=30, pass_band=0.05)
        sv = np.asarray(shell.points, np.float64)
        sf = np.asarray(shell.faces).reshape(-1, 4)[:, 1:].astype(np.int64)
        s0, s1, s2 = sv[sf[:, 0]], sv[sf[:, 1]], sv[sf[:, 2]]
        if np.einsum("ij,ij->i", s0, np.cross(s1, s2)).sum() < 0:
            sf = sf[:, ::-1].copy()
        if hollow:
            sf = np.concatenate([sf, faces[:, ::-1] + len(sv)])
            sv = np.concatenate([sv, verts])
        b.add("glass", (sv, sf))
        b.value("shell_outer_size", float(sv.max(axis=0)[0] - sv.min(axis=0)[0]), "nm")
    b.value("volume", volume, "nm³")
    b.value("equivalent_sphere_diameter", (6 * volume / math.pi) ** (1 / 3), "nm")
    b.value("surface_area", area, "nm²")
    b.value("mesh_spacing", spacing, "nm")
    if c.twist == 0 and c.tilt == 0 and c.offset == 0:
        b.issue("warning", "chiral_no_twist")
    if c.gap_width >= c.edge / 4:
        b.issue("warning", "chiral_gap_too_wide", limit=c.edge / 4)
    if c.gap_depth >= c.edge / 3:
        b.issue("warning", "chiral_gap_too_deep", limit=c.edge / 3)
    if c.gap_width < 2.5 * spacing:
        b.issue("warning", "chiral_mesh_too_coarse", spacing=spacing, needed=math.ceil(2.5 * 2 * half_span / c.gap_width))
    b.physics["body"] = {"material": c.material, "volume": volume}
    return b


def nanocrystal_sdf(c: s.Nanocrystal, p: np.ndarray) -> np.ndarray:
    """나노결정 부호 거리(안쪽 음수). 모서리는 작은 모양을 corner_radius 만큼 부풀려 둥글게 한다(정육면체는 정확, 나머지는 근사)."""
    half = c.size / 2
    rc = min(c.corner_radius, 0.45 * half)
    x, y, z = np.abs(p[..., 0]), np.abs(p[..., 1]), np.abs(p[..., 2])
    if c.shape == "sphere":
        return np.linalg.norm(p, axis=-1) - half
    if c.shape == "cube":
        return _rounded_box_sdf(p, half, rc)
    if c.shape == "rod":  # 축 +Y, 반구 끝
        h = max(0.0, c.size * c.aspect / 2 - half)
        q = np.stack([p[..., 0], np.clip(p[..., 1], -h, h) - p[..., 1], p[..., 2]], axis=-1)
        return np.linalg.norm(q, axis=-1) - half
    inner = half - rc * (math.sqrt(3) if c.shape == "octahedron" else math.sqrt(2))
    octa = (x + y + z - inner) / math.sqrt(3)
    if c.shape == "octahedron":
        return octa - rc
    if c.shape == "rhombic_dodecahedron":
        return (np.maximum(np.maximum(x + y, y + z), x + z) - inner) / math.sqrt(2) - rc
    cube = _rounded_box_sdf(p, half - rc, 0.0)  # cuboctahedron = 정육면체 ∩ 모서리 가운데를 지나는 팔면체
    octa = (x + y + z - 2 * (half - rc)) / math.sqrt(3)
    return np.maximum(cube, octa) - rc


def nanocrystal(c: s.Nanocrystal) -> Built:
    b = Built(method=(
        "signed distance field on a cubic grid (sphere, rounded cube, octahedron |x|+|y|+|z|, rhombic dodecahedron max(|x|+|y|, ...), "
        "cuboctahedron = cube ∩ octahedron through the edge midpoints, rod = capsule along +Y), corners rounded by inflating a smaller shape; "
        "surface by VTK flying edges + Taubin smoothing. Achiral: the mirror image is the same shape."
    ))
    import pyvista as pv

    n = c.resolution
    span = max(c.size, c.size * c.aspect if c.shape == "rod" else 0) / 2 * 1.1 + 1.0
    coords = np.linspace(-span, span, n + 1)
    X, Y, Z = np.meshgrid(coords, coords, coords, indexing="ij")
    values = nanocrystal_sdf(c, np.stack([X, Y, Z], axis=-1))
    spacing = float(coords[1] - coords[0])
    grid = pv.ImageData(dimensions=(n + 1, n + 1, n + 1), spacing=(spacing,) * 3, origin=(float(coords[0]),) * 3)
    grid.point_data["sdf"] = values.ravel(order="F")
    surface = grid.contour([0.0], scalars="sdf", method="flying_edges").triangulate().clean().smooth_taubin(n_iter=10, pass_band=0.2)
    verts = np.asarray(surface.points, np.float64)
    faces = np.asarray(surface.faces).reshape(-1, 4)[:, 1:].astype(np.int64)
    v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    volume = float(np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum() / 6)
    if volume < 0:
        faces = faces[:, ::-1].copy()
        volume = -volume
    b.add("main", (verts, faces))
    b.value("volume", volume, "nm³")
    b.value("equivalent_sphere_diameter", (6 * volume / math.pi) ** (1 / 3), "nm")
    b.value("mesh_spacing", spacing, "nm")
    b.physics["body"] = {"material": c.material, "volume": volume}
    return b


def rod_stack(c: s.RodStack) -> Built:
    b = Built(method="rods perpendicular to +Y, rod i at y = (i − (N−1)/2)·separation, rotated by i·twist about +Y")
    radius = c.diameter / 2
    centers, directions = [], []
    for i in range(c.rods):
        theta = math.radians(c.twist) * i
        d = np.array([math.cos(theta), 0.0, -math.sin(theta)])
        center = np.array([0.0, (i - (c.rods - 1) / 2) * c.separation, 0.0])
        centers.append(center)
        directions.append(d)
        b.add("main", capsule(center, d, max(c.length, c.diameter), radius))
    b.value("total_height", (c.rods - 1) * c.separation + c.diameter, "nm")
    b.value("aspect_ratio", c.length / c.diameter, None)
    b.value("gap", c.separation - c.diameter, "nm")
    b.value("total_twist", (c.rods - 1) * c.twist, "deg")
    if c.diameter >= c.length:
        b.issue("error", "chiral_rod_too_thick")
    if c.separation <= c.diameter:
        b.issue("error", "chiral_rods_overlap", gap=c.separation - c.diameter)
    if c.twist < 5 or c.twist > 85:
        b.issue("warning", "chiral_twist_near_achiral")
    b.physics["rods"] = {"centers": np.asarray(centers), "directions": np.asarray(directions), "length": c.length,
                         "diameter": c.diameter, "material": c.material}
    tips = np.asarray(centers) + np.asarray(directions) * c.length / 2
    b.measured_handedness = measured_handedness(tips) if c.rods >= 2 else None
    return b


def _lattice(nx: int, ny: int, period: float) -> np.ndarray:
    xs = (np.arange(nx) - (nx - 1) / 2) * period
    zs = (np.arange(ny) - (ny - 1) / 2) * period
    return np.array([[x, 0.0, z] for z in zs for x in xs])


def _substrate(b: Built, nx: int, ny: int, period: float, thickness: float) -> None:
    if thickness <= 0:
        return
    verts, faces, _ = g.box([nx * period, thickness, ny * period])
    b.add("substrate", (verts + [0.0, -thickness / 2, 0.0], faces))


def gammadion(c: s.Gammadion) -> Built:
    b = Built(method="4 L-shaped arms in XZ: arm k along k·90°, then bent by +90° about +Y (counter-clockwise seen from +Y)")
    units = _lattice(c.nx, c.ny, c.period)
    unit = []
    for k in range(4):
        d = np.array([math.cos(k * math.pi / 2), 0.0, -math.sin(k * math.pi / 2)])
        bend = np.array([math.cos((k + 1) * math.pi / 2), 0.0, -math.sin((k + 1) * math.pi / 2)])
        corner = d * c.arm_length
        unit.append(bar([0, 0, 0], corner, c.width, c.thickness))
        unit.append(bar(corner, corner + bend * c.bend_length, c.width, c.thickness))
    unit_verts, unit_faces = merge(unit)
    b.add("main", merge([(unit_verts + p, unit_faces) for p in units]))
    _substrate(b, c.nx, c.ny, c.period, c.substrate_thickness)
    reach = max(c.arm_length, c.bend_length) + c.width / 2
    b.value("unit_size", 2 * reach, "nm")
    b.value("units", c.nx * c.ny, None)
    b.value("fill_gap", c.period - 2 * reach, "nm")
    if 2 * reach >= c.period:
        b.issue("error", "chiral_units_overlap", gap=c.period - 2 * reach)
    if c.width >= c.arm_length:
        b.issue("warning", "chiral_arms_merge")
    if c.substrate_thickness <= 0:
        b.issue("warning", "chiral_planar_without_substrate")
    b.physics["units"] = {"centers": units, "material": c.material}
    return b


def helix_array(c: s.HelixArray) -> Built:
    b = Built(method="wire helices standing on +Y: centre line (r cos t, p·t/2π, −r sin t), square lattice in XZ")
    path = g.helix_points({"handedness": "right", "turns": c.turns, "radius": c.radius, "pitch": c.pitch})
    path[:, 1] += c.turns * c.pitch / 2 + c.wire_diameter / 2
    tube = g.tube(path, c.wire_diameter / 2, sides=16)
    caps = g.spheres(path[[0, -1]], c.wire_diameter / 2, 2)
    one = merge([tube, caps])
    units = _lattice(c.nx, c.ny, c.period)
    b.add("main", merge([(one[0] + p, one[1]) for p in units]))
    _substrate(b, c.nx, c.ny, c.period, c.substrate_thickness)
    outer = 2 * (c.radius + c.wire_diameter / 2)
    b.value("height", c.turns * c.pitch + c.wire_diameter, "nm")
    b.value("outer_diameter", outer, "nm")
    b.value("wire_length", c.turns * math.hypot(2 * math.pi * c.radius, c.pitch), "nm")
    b.value("pitch_angle", math.degrees(math.atan2(c.pitch, 2 * math.pi * c.radius)), "deg")
    if outer >= c.period:
        b.issue("error", "chiral_units_overlap", gap=c.period - outer)
    if c.wire_diameter >= c.pitch:
        b.issue("error", "chiral_turns_overlap")
    if c.wire_diameter / 2 >= c.radius:
        b.issue("error", "chiral_axis_overlap")
    b.physics["units"] = {"centers": units, "material": c.material}
    b.measured_handedness = measured_handedness(path)
    return b


def ciss_device(c: s.CissDevice) -> Built:
    b = Built(method="schematic: electrode slab, molecules as single-strand helices along +Y, probe above (not a calculation)")
    sites = _lattice(c.columns, c.columns, c.spacing)
    width = c.columns * c.spacing
    verts, faces, _ = g.box([width, c.electrode_thickness, width])
    b.add("main", (verts + [0.0, -c.electrode_thickness / 2, 0.0], faces))
    turns = c.molecule_length / c.pitch
    path = g.helix_points({"handedness": "right", "turns": turns, "radius": c.helix_radius, "pitch": c.pitch}, per_turn=48)
    path[:, 1] += c.molecule_length / 2
    strand = g.tube(path, c.strand_diameter / 2, sides=10)
    b.add("molecule", merge([(strand[0] + p, strand[1]) for p in sites]))
    gap = max(0.1 * c.spacing, 0.3)
    top = c.molecule_length + gap
    if c.probe == "tip":
        height = max(3 * c.spacing, 2 * c.molecule_length / 3)
        b.add("probe", cone_between([0, top + height, 0], [0, top, 0], height * 0.45, 32))
    elif c.probe == "electrode":
        verts, faces, _ = g.box([width, c.electrode_thickness, width])
        b.add("main", (verts + [0.0, top + c.electrode_thickness / 2, 0.0], faces))
    if c.preferred_spin != "unset":
        direction = 1.0 if c.preferred_spin == "parallel" else -1.0
        x = c.helix_radius + c.spacing * 0.45
        for y in np.linspace(c.molecule_length * 0.2, c.molecule_length * 0.8, 3):
            b.add("spin", g.spheres(np.array([[x, y, 0.0]]), c.strand_diameter * 0.9, 2))
            for piece in arrow([x, y, 0], [x, y + direction * c.molecule_length * 0.18, 0], c.strand_diameter * 0.18,
                               c.strand_diameter * 1.2, c.strand_diameter * 0.5):
                b.add("spin", piece)
    outer = 2 * (c.helix_radius + c.strand_diameter / 2)
    b.value("turns", turns, "turn")
    b.value("molecules", c.columns * c.columns, None)
    b.value("molecule_gap", c.spacing - outer, "nm")
    if outer >= c.spacing:
        b.issue("error", "chiral_units_overlap", gap=c.spacing - outer)
    if c.strand_diameter >= c.pitch:
        b.issue("error", "chiral_turns_overlap")
    if c.strand_diameter / 2 >= c.helix_radius:
        b.issue("error", "chiral_axis_overlap")
    b.issue("info", "chiral_schematic")
    b.measured_handedness = measured_handedness(path)
    return b


def cpl_beam(c: s.CplBeam) -> Built:
    b = Built(method="E(z) = A[x̂ cos(kz+φ) − h ŷ sin(kz+φ)], k = 2π/λ, propagation +Z; vectors drawn from the axis")
    length = c.periods * c.wavelength
    k = 2 * math.pi / c.wavelength
    phase = math.radians(c.phase)
    samples = max(2, int(math.ceil(c.periods * 96)) + 1)
    z = np.linspace(0, length, samples)
    tips = np.column_stack([c.amplitude * np.cos(k * z + phase), -c.amplitude * np.sin(k * z + phase), z - length / 2])
    thin = c.amplitude * 0.025
    b.add("main", g.tube(tips, thin, sides=10))
    count = max(1, int(round(c.periods * c.arrows_per_wavelength)))
    for zi in np.linspace(0, length, count + 1):
        tip = [c.amplitude * math.cos(k * zi + phase), -c.amplitude * math.sin(k * zi + phase), zi - length / 2]
        for piece in arrow([0, 0, zi - length / 2], tip, thin * 0.6, c.amplitude * 0.16, thin * 2.4):
            b.add("main", piece)
    for piece in arrow([0, 0, -length / 2 - c.amplitude * 0.3], [0, 0, length / 2 + c.amplitude * 0.6], thin * 0.5,
                       c.amplitude * 0.3, thin * 3):
        b.add("axis", piece)
    b.value("photon_energy", HC_EV_NM / c.wavelength, "eV")
    b.value("frequency", C_M_S / (c.wavelength * 1e-9) / 1e12, "THz")
    b.value("wavenumber", 1e7 / c.wavelength, "cm⁻¹")
    b.value("length", length, "nm")
    b.issue("info", "chiral_display_amplitude")
    b.measured_handedness = measured_handedness(tips, axis=2)
    return b


BUILDERS = {
    "particle_helix": particle_helix,
    "helicoid": helicoid,
    "nanocrystal": nanocrystal,
    "rod_stack": rod_stack,
    "gammadion": gammadion,
    "helix_array": helix_array,
    "ciss_device": ciss_device,
    "cpl_beam": cpl_beam,
}


def _composed(structure) -> Built:
    from app.composed.build import build as make

    return make(structure)


BUILDERS["composed"] = _composed


def build(structure) -> Built:
    """설정 → 결과. 오른손으로 만들고 왼손이면 반사한다."""
    name = structure.model
    built = BUILDERS[name](structure)
    hand_field = s.HAND_FIELD[name]
    mirrored = getattr(structure, hand_field) == s.HAND_VALUES[hand_field][1]
    if mirrored:
        reflect(built, axis=1 if name == "cpl_beam" else 2)
        if built.measured_handedness:
            built.measured_handedness = "left" if built.measured_handedness == "right" else "right"
    grouped: dict[str, list] = {}
    for role, verts, faces in built.parts:
        grouped.setdefault(role, []).append((verts, faces))
    built.parts = [(role, *(meshes[0] if len(meshes) == 1 else merge(meshes))) for role, meshes in grouped.items()]
    if built.triangles() > TRIANGLE_LIMIT:
        built.issue("error", "chiral_too_large", triangles=built.triangles(), limit=TRIANGLE_LIMIT)
    return built
