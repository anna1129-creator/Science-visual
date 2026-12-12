"""부품 조립 구조 → 부품마다 메시.

- 깎기 · 붙이기 · 껍데기 · 씌우기가 없는 부품은 입체를 바로 메시로 만들어 되풀이한 자리마다 놓는다.
- 섞는 부품은 부호 거리 격자(긴 쪽 resolution 칸)에서 셈하고 겉면을 뽑는다. 얇은 곳이 있으면 격자를 더 촘촘히 한다.
- 만들 수 없는 부품은 빼고 이유를 알린다(나머지는 그대로 그린다).
"""

from __future__ import annotations

import json
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

import numpy as np

from app.composed import expr, repeat
from app.composed.schema import Composed, Part, Solid
from app.composed.solids import FAR, Shape

MAX_CELLS = 220          # 격자 긴 쪽 최대 칸
MAX_TRIANGLES = 1_200_000
SHARP = 35.0             # 이보다 꺾인 모서리는 또렷하게(꼭짓점을 나눔)
SMOOTH = 60.0            # 격자에서 뽑은 겉면은 더 크게 꺾인 곳만


KEEP = 80
_MADE: "OrderedDict[str, tuple[np.ndarray, np.ndarray]]" = OrderedDict()
_LOCK = threading.Lock()


@dataclass
class Placed:
    """수로 바꾼 입체와 그 자리들."""

    shape: Shape
    at: list[repeat.Transform]

    def bounds(self) -> tuple[np.ndarray, np.ndarray] | None:
        box = self.shape.box()
        if box is None:
            return None
        lo, hi = box
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        world = np.concatenate([corners @ m.T + t for m, t in self.at])
        return world.min(axis=0), world.max(axis=0)


@dataclass
class Result:
    verts: np.ndarray
    faces: np.ndarray
    copies: int
    volume: float


@dataclass
class Grid:
    axes: list[np.ndarray]
    step: float

    @property
    def shape(self):
        return tuple(len(a) for a in self.axes)


@dataclass
class Maker:
    """구조 하나를 만드는 동안의 값 · 알림 · 이미 계산한 것."""

    composed: Composed
    issues: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self.scope = self.composed.scope()
        self.by_id = {p.id: p for p in self.composed.parts}

    def issue(self, level: str, code: str, **params) -> None:
        self.issues.append({"level": level, "code": code, "params": params})

    def placed(self, solid: Solid) -> Placed:
        return Placed(Shape(solid, self.scope), repeat.placed(solid, self.scope))

    # ---------- 부품의 성질 ----------

    def simple(self, part: Part) -> bool:
        """격자가 필요 없는 부품인가(바탕 입체 하나뿐)."""
        return bool(part.solid) and not (part.join or part.cuts or part.within or part.hollow is not None)

    def copies_core(self, part: Part) -> bool:
        """씌운 층을 속 입체 하나에서 만들어 자리마다 놓는가. 층을 따로 깎는데 속 부품이 하나뿐이면 장면 좌표에서 그대로 깎는다."""
        core = self.by_id[part.coat.of]
        return self.simple(core) and bool(core.solid.repeats or not (part.join or part.cuts or part.within))

    def repeats(self, part: Part) -> list:
        """부품을 통째로 놓을 자리들. 씌운 층은 속 부품을 따라간다."""
        own = repeat.spread([(np.eye(3), np.zeros(3))], part.repeats, self.scope)
        if not part.coat:
            return own
        core = self.by_id[part.coat.of]
        inner = repeat.placed(core.solid, self.scope) if self.copies_core(part) else [(np.eye(3), np.zeros(3))]
        return [(a @ c @ m, a @ (c @ t + u) + v) for a, v in own for c, u in self.repeats(core) for m, t in inner]

    # ---------- 격자 ----------

    def extent(self, part: Part) -> tuple[np.ndarray, np.ndarray, float]:
        """부품(되풀이 전)이 차지하는 상자와 가장 얇은 길이."""
        if part.coat:
            core = self.by_id[part.coat.of]
            lo, hi, _ = self._unit(core) if self.copies_core(part) else self.extent(core)
            thick = expr.number(part.coat.thickness, self.scope)
            if thick <= 0:
                raise expr.ExprError(str(part.coat.thickness), "size_not_positive", "thickness")
            lo, hi, thin = lo - thick, hi + thick, thick
        else:
            boxes = [p.bounds() for p in map(self.placed, [part.solid, *part.join])]
            known = [b for b in boxes if b is not None]
            lo = np.min([b[0] for b in known], axis=0) if known else np.full(3, -FAR)
            hi = np.max([b[1] for b in known], axis=0) if known else np.full(3, FAR)
            thin = min(Shape(s, self.scope).thinnest() for s in (part.solid, *part.join))
        if part.within:
            boxes = [b for b in (self.placed(s).bounds() for s in part.within) if b is not None]
            if boxes:
                lo = np.maximum(lo, np.min([b[0] for b in boxes], axis=0))
                hi = np.minimum(hi, np.max([b[1] for b in boxes], axis=0))
        if part.hollow is not None:
            wall = expr.number(part.hollow, self.scope)
            if wall <= 0:
                raise expr.ExprError(str(part.hollow), "size_not_positive", "hollow")
            thin = min(thin, wall)
        if not np.all(hi > lo) or np.abs([lo, hi]).max() >= FAR:
            raise expr.ExprError(part.id, "part_has_no_extent")
        return lo, hi, thin

    def _unit(self, part: Part) -> tuple[np.ndarray, np.ndarray, float]:
        """단순한 부품의 입체 하나(자기 좌표)."""
        shape = Shape(part.solid, self.scope)
        lo, hi = shape.box()
        return lo, hi, shape.thinnest()

    def grid(self, part: Part) -> Grid:
        lo, hi, thin = self.extent(part)
        span = float((hi - lo).max())
        need = int(np.ceil(span / max(thin, 1e-12) * 2.5))
        most = min(MAX_CELLS, round(2.2 * self.composed.resolution))
        cells = int(np.clip(need, self.composed.resolution, most))
        if need > 1.3 * most:
            self.issue("warning", "composed_too_thin", part=part.label or part.id, thin=round(thin, 4), step=round(span / cells, 4))
        step = span / cells
        # 격자점이 대칭면 위에 딱 놓이지 않게 조금 비켜 놓는다(평평한 면이 톱니처럼 되지 않게)
        axes = [np.arange(lo[i] - 2.37 * step, hi[i] + 2.4 * step, step) for i in range(3)]
        return Grid(axes, step)

    def union(self, solids: list[Solid], grid: Grid, margin: float, only: np.ndarray | None = None) -> np.ndarray:
        """입체들을 합친 거리. 입체마다 자기 둘레(margin)까지만, only 가 있으면 그 점들만 계산하고 나머지는 '멀다'."""
        out = np.full(grid.shape, FAR, np.float32)
        for item in map(self.placed, solids):
            self._stamp(out, item.shape, item.at, grid, margin, only)
        return out

    def _stamp(self, out: np.ndarray, shape: Shape, at: list, grid: Grid, margin: float, only: np.ndarray | None = None) -> None:
        for m, t in at:
            one = Placed(shape, [(m, t)]).bounds()
            if one is None:
                window = tuple(slice(0, len(a)) for a in grid.axes)
            else:
                window = tuple(slice(int(np.searchsorted(a, one[0][i] - margin)), int(np.searchsorted(a, one[1][i] + margin))) for i, a in enumerate(grid.axes))
            if any(w.stop <= w.start for w in window):
                continue
            # 큰 상자는 얇게 나눠 계산한다(점 좌표가 메모리를 한꺼번에 차지하지 않게)
            first = window[0]
            across = (window[1].stop - window[1].start) * (window[2].stop - window[2].start)
            thick = max(1, 400_000 // max(1, across))
            for x0 in range(first.start, first.stop, thick):
                slab = (slice(x0, min(x0 + thick, first.stop)), *window[1:])
                pts = np.stack(np.meshgrid(*[a[w] for a, w in zip(grid.axes, slab)], indexing="ij"), axis=-1)
                if only is None:
                    out[slab] = np.minimum(out[slab], shape.distance((pts - t) @ m))
                elif (need := only[slab]).any():
                    part = out[slab]
                    part[need] = np.minimum(part[need], shape.distance((pts[need] - t) @ m))

    def field(self, part: Part, grid: Grid, margin: float) -> np.ndarray:
        """부품(되풀이 전)의 거리."""
        if part.coat:
            core = self.by_id[part.coat.of]
            thick = expr.number(part.coat.thickness, self.scope)
            if self.copies_core(part):
                inner = np.full(grid.shape, FAR, np.float32)
                self._stamp(inner, Shape(core.solid, self.scope), [(np.eye(3), np.zeros(3))], grid, margin + thick)
            else:
                inner = self.field(core, grid, margin + thick)
            body = np.maximum(inner - thick, -(inner + 0.5 * grid.step))  # 속면은 속 부품 안으로 살짝 넣어 겹쳐 깜빡이지 않게
            if part.join:
                body = np.minimum(body, self.union(part.join, grid, margin))
        else:
            body = self.union([part.solid, *part.join], grid, margin)
        if part.hollow is not None:
            body = np.maximum(body, -(body + expr.number(part.hollow, self.scope)))
        if part.cuts:
            body = np.maximum(body, -self.union(part.cuts, grid, margin, body < margin))
        if part.within:
            body = np.maximum(body, self.union(part.within, grid, margin, body < margin))
        return body

    # ---------- 메시 ----------

    def _key(self, part: Part, many: int) -> str:
        """모양을 정하는 것(부품의 모양 칸 · 씌운 속 부품 · 쓰인 값 · 격자)만으로 만든 열쇠. 이름 · 색이 바뀌어도 같다."""
        chain, one = [], part
        while one is not None:
            chain.append(one.model_dump(include={"solid", "coat", "join", "cuts", "within", "hollow"}))
            one = self.by_id[one.coat.of] if one.coat else None
        text = json.dumps(chain, sort_keys=True)
        used = {k: v for k, v in self.scope.items() if re.search(rf"\b{k}\b", text)}
        return f"{text}|{sorted(used.items())}|{self.composed.resolution}|{many if self.simple(part) else 0}"

    def unit(self, part: Part, many: int) -> tuple[np.ndarray, np.ndarray]:
        """되풀이 전 부품 하나의 메시. 같은 모양은 다시 만들지 않는다(단계마다 · 영상 물체마다 같은 부품이 나온다)."""
        key = self._key(part, many)
        with _LOCK:
            if key in _MADE:
                _MADE.move_to_end(key)
                return _MADE[key]
        made = self._unit_mesh(part, many)
        with _LOCK:
            _MADE[key] = made
            while len(_MADE) > KEEP:
                _MADE.popitem(last=False)
        return made

    def _unit_mesh(self, part: Part, many: int) -> tuple[np.ndarray, np.ndarray]:
        if self.simple(part):
            shape = Shape(part.solid, self.scope)
            made = shape.direct(many)
            if made is not None:
                return tidy(*made, SHARP)
        grid = self.grid(_bare(part) if self.simple(part) else part)
        source = _bare(part) if self.simple(part) else part
        body = self.field(source, grid, 3 * grid.step)
        if body.min() >= 0:
            raise expr.ExprError(part.id, "part_is_empty")
        return contour(body, grid)

    def part(self, part: Part) -> Result:
        at = self.repeats(part)
        if self.simple(part):
            at = [(a @ m, a @ t + u) for a, u in at for m, t in repeat.placed(part.solid, self.scope)]
        if len(at) > repeat.MAX_COPIES:
            raise repeat.TooMany(len(at))
        verts, faces = self.unit(part, len(at))
        if len(at) * len(faces) > MAX_TRIANGLES:
            raise repeat.TooMany(len(at))
        volume = abs(signed_volume(verts, faces)) * len(at)
        world = np.concatenate([verts @ m.T + t for m, t in at])
        index = (faces[None] + (np.arange(len(at)) * len(verts))[:, None, None]).reshape(-1, 3)
        return Result(world, index, len(at), volume)


def _bare(part: Part) -> Part:
    """자리 · 되풀이를 뗀 부품(자기 좌표에서 한 번만 만들기)."""
    return part.model_copy(update={"solid": part.solid.model_copy(update={"position": [0.0, 0.0, 0.0], "axis": [0.0, 1.0, 0.0], "spin": 0.0, "repeats": []})})


def signed_volume(verts: np.ndarray, faces: np.ndarray) -> float:
    a, b, c = (verts[faces[:, i]] for i in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def tidy(verts: np.ndarray, faces: np.ndarray, angle: float) -> tuple[np.ndarray, np.ndarray]:
    """겹친 점을 합치고, 바깥을 보게 감고, 꺾인 모서리에서 꼭짓점을 나눈다."""
    import pyvista as pv

    surface = pv.PolyData(np.asarray(verts, np.float64), np.column_stack([np.full(len(faces), 3), faces]).ravel()).clean(tolerance=1e-7)
    v = np.asarray(surface.points, np.float64)
    f = np.asarray(surface.faces).reshape(-1, 4)[:, 1:].astype(np.int64)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    if signed_volume(v, f) < 0:
        f = f[:, ::-1].copy()
    split = pv.PolyData(v, np.column_stack([np.full(len(f), 3), f]).ravel()).compute_normals(
        cell_normals=False, split_vertices=True, feature_angle=angle, consistent_normals=False, auto_orient_normals=False)
    return np.asarray(split.points, np.float64), np.asarray(split.faces).reshape(-1, 4)[:, 1:].astype(np.int64)


def contour(body: np.ndarray, grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    import pyvista as pv

    image = pv.ImageData(dimensions=body.shape, spacing=(grid.step,) * 3, origin=tuple(float(a[0]) for a in grid.axes))
    image.point_data["d"] = np.clip(body, -4 * grid.step, 4 * grid.step).ravel(order="F")
    surface = image.contour([0.0], scalars="d", method="flying_edges").triangulate().clean().smooth_taubin(n_iter=12, pass_band=0.15)
    return tidy(np.asarray(surface.points), np.asarray(surface.faces).reshape(-1, 4)[:, 1:], SMOOTH)
