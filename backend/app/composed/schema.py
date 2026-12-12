"""부품을 조립해 만드는 구조. 정해진 모형 목록에서 고르지 않고, 논문에 적힌 생김새를 값 · 부품 · 되풀이로 적는다.

- values: 논문에서 온 수(단위 · 쪽 · 인용문 · 근거 종류). 부품의 길이 칸은 이 이름을 쓴 식이라, 값을 바꾸면 모양이 따라 바뀐다.
- parts: 부품마다 바탕 입체 하나 + join(붙이기) · cuts(깎기) · within(안쪽만) · hollow(껍데기만) · coat(다른 부품 씌우기), 그다음 자리와 되풀이.
- 길이는 nm, 각도는 도(°). 입체의 긴 축은 +Y. 모양은 오른손 쪽으로 적고 handedness = left 면 거울상으로 뒤집는다.
"""

from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from app.composed import expr
from app.types import Strict

Expr = Annotated[str, Field(min_length=1, max_length=expr.MAX_LENGTH)] | Annotated[float, Field(allow_inf_nan=False)]
Id = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Triple = Annotated[list[Expr], Field(min_length=3, max_length=3)]
Basis = Literal["stated_in_text", "measured_from_figure", "assumed", "user"]

SolidKind = Literal["sphere", "ellipsoid", "box", "cylinder", "cone", "capsule", "prism", "torus", "polyhedron", "extrude", "revolve", "tube",
                    "network", "implicit"]
# 입체마다 쓰는 칸: (꼭 있어야 하는 칸, 없어도 되는 칸). round = 모서리 둥글리기 반지름
DIMS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "sphere": (("radius",), ()),
    "ellipsoid": (("x", "y", "z"), ()),                       # 세 방향 전체 폭
    "box": (("x", "y", "z"), ("round",)),                     # 세 방향 전체 폭
    "cylinder": (("radius", "height"), ("round",)),
    "cone": (("bottom", "top", "height"), ()),                # 아래 · 위 반지름(0 이면 뾰족)
    "capsule": (("radius", "length"), ()),                    # 끝에서 끝까지 길이
    "prism": (("sides", "radius", "height"), ("round",)),     # 정 n 각기둥, 꼭짓점까지 반지름
    "torus": (("radius", "tube"), ()),
    "polyhedron": ((), ("round",)),                           # facets: 결정면(hkl)과 중심에서 거리
    "extrude": (("height",), ("round", "width")),            # points: XZ 평면 윤곽 [x, z]. width 를 주면 points 는 가운데 선(휜 홈 · 길 · 벽)
    "revolve": ((), ("round",)),                              # points: [반지름, 높이] 윤곽을 Y 축 둘레로
    "tube": (("radius",), ("turns", "coil_radius", "pitch", "samples")),  # points [x, y, z] · path 식 · 나선(turns, coil_radius, pitch)
    "network": (("cell", "wall"), ()),                        # 자이로이드 등 구멍이 이어진 벽. within 으로 테두리를 준다
    "implicit": (("x", "y", "z"), ()),                        # formula(x, y, z) < 0 인 곳. x, y, z 는 살필 범위의 전체 폭
}
REPEAT_DIMS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "grid": ((), ("nx", "ny", "nz", "dx", "dy", "dz")),       # 가운데 맞춘 격자
    "hex": (("nx", "nz", "spacing"), ("ny", "dy")),           # XZ 평면 벌집(육방) 배열
    "ring": (("count", "radius"), ("turn", "start")),         # Y 축 둘레 고리(turn = 몇 도에 걸쳐, 기본 360)
    "helix": (("count", "radius", "pitch", "turns"), ()),     # Y 축 둘레 나선(처음과 끝 포함)
    "stack": (("count", "step"), ("twist",)),                 # Y 축으로 쌓기, 하나마다 twist 도씩
    "on_sphere": (("count", "radius"), ("jitter",)),          # 공 겉에 고르게(+Y 가 바깥쪽)
    "scatter": (("count", "x", "y", "z"), ("gap", "seed")),   # 상자 안에 흩뿌리기(가운데끼리 gap 이상)
    "symmetry": ((), ()),                                     # group 의 회전마다
}
Group = Literal["cubic", "tetrahedral", "twofold", "threefold", "fourfold", "sixfold"]


def _check_dims(kind: str, dims: dict, table: dict) -> None:
    need, extra = table[kind]
    missing = [n for n in need if n not in dims]
    if missing:
        raise ValueError(f"{kind} needs {', '.join(missing)}")
    unknown = sorted(set(dims) - set(need) - set(extra))
    if unknown:
        raise ValueError(f"{kind} has no {', '.join(unknown)}")


class Value(Strict):
    """논문에서 온(또는 정한) 수 하나."""

    name: Id
    label: str = Field("", max_length=120)
    value: float = Field(allow_inf_nan=False)
    unit: Literal["nm", "deg", "count", "ratio"] = "nm"
    basis: Basis = "assumed"
    page: int | None = Field(None, ge=1, le=100_000)
    quote: str = Field("", max_length=600)
    note: str = Field("", max_length=300)
    verified: bool | None = None  # 인용문이 논문 원문에 그대로 있는지(서버가 대조, 모르면 None)


class Facet(Strict):
    """결정면 무리 {hkl}. 정육면체 대칭으로 모두 펼친다. distance = 중심에서 면까지."""

    h: int = Field(ge=-9, le=9)
    k: int = Field(ge=-9, le=9)
    l: int = Field(ge=-9, le=9)  # noqa: E741 - 밀러 지수
    distance: Expr
    family: bool = True  # False 면 (hkl) 한 면과 그 반대면만

    @model_validator(mode="after")
    def _not_zero(self):
        if self.h == self.k == self.l == 0:
            raise ValueError("facet (000) has no direction")
        return self


class Repeat(Strict):
    kind: Literal["grid", "hex", "ring", "helix", "stack", "on_sphere", "scatter", "symmetry"]
    dims: dict[Id, Expr] = Field(default_factory=dict, max_length=8)
    group: Group | None = None

    @model_validator(mode="after")
    def _dims(self):
        _check_dims(self.kind, self.dims, REPEAT_DIMS)
        if self.kind == "symmetry" and self.group is None:
            raise ValueError("symmetry needs group")
        return self


class Solid(Strict):
    """입체 하나와 그 자리 · 되풀이."""

    kind: SolidKind
    dims: dict[Id, Expr] = Field(default_factory=dict, max_length=8)
    points: list[Annotated[list[Expr], Field(min_length=2, max_length=3)]] = Field(default_factory=list, max_length=200)
    facets: list[Facet] = Field(default_factory=list, max_length=12)
    path: Triple | None = None            # tube: x(t), y(t), z(t), t = 0..1
    formula: str | None = Field(None, max_length=expr.MAX_LENGTH)  # implicit: x, y, z 의 식
    variant: Literal["gyroid", "diamond", "primitive"] | None = None  # network
    position: Triple = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    axis: Triple = Field(default_factory=lambda: [0.0, 1.0, 0.0])  # 입체의 +Y 가 향할 방향
    spin: Expr = 0.0                      # 그 축 둘레로 돌리기(°)
    repeats: list[Repeat] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _shape(self):
        _check_dims(self.kind, self.dims, DIMS)
        if self.kind == "polyhedron" and not self.facets:
            raise ValueError("polyhedron needs facets")
        least = 2 if self.kind == "extrude" and "width" in self.dims else 3
        if self.kind in ("extrude", "revolve") and (len(self.points) < least or any(len(p) != 2 for p in self.points)):
            raise ValueError(f"{self.kind} needs {least} or more [a, b] points")
        if self.kind == "tube":
            coil = [n in self.dims for n in ("turns", "coil_radius", "pitch")]
            if any(coil) and not all(coil):
                raise ValueError("tube helix needs turns, coil_radius and pitch")
            if not all(coil) and self.path is None and (len(self.points) < 2 or any(len(p) != 3 for p in self.points)):
                raise ValueError("tube needs points, path or a helix")
        if self.kind == "implicit" and not self.formula:
            raise ValueError("implicit needs formula")
        if self.kind == "network" and self.variant is None:
            self.variant = "gyroid"
        return self


class Coat(Strict):
    """다른 부품 겉을 같은 두께로 덮는 층."""

    of: Id
    thickness: Expr


class Part(Strict):
    id: Id
    label: str = Field("", max_length=120)
    material: str = Field("", max_length=60)           # 논문에 적힌 물질 이름(Au · SiO2 · polystyrene …)
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")  # 없으면 물질 표 → 순서 색
    finish: Literal["metal", "glass", "glossy", "matte"] | None = None
    opacity: float = Field(1.0, gt=0, le=1)
    solid: Solid | None = None
    coat: Coat | None = None
    join: list[Solid] = Field(default_factory=list, max_length=20)
    cuts: list[Solid] = Field(default_factory=list, max_length=20)
    within: list[Solid] = Field(default_factory=list, max_length=8)
    hollow: Expr | None = None                          # 벽 두께(속을 비움)
    repeats: list[Repeat] = Field(default_factory=list, max_length=4)  # 깎기까지 끝난 부품을 통째로 되풀이
    quote: str = Field("", max_length=600)              # 이 부품이 이렇게 생겼다고 적힌 문장
    page: int | None = Field(None, ge=1, le=100_000)
    verified: bool | None = None

    @model_validator(mode="after")
    def _one_base(self):
        if (self.solid is None) == (self.coat is None):
            raise ValueError("a part needs either solid or coat")
        if self.solid and self.solid.kind == "network" and not self.within:
            raise ValueError("network needs within (its outer boundary)")
        return self

    def solids(self) -> list[Solid]:
        return [s for s in (self.solid, *self.join, *self.cuts, *self.within) if s is not None]


class Composed(Strict):
    """부품 조립 구조. 다른 카이랄 모형과 같은 자리(scene.objects[].shape.chiral)에 들어간다."""

    model: Literal["composed"] = "composed"
    handedness: Literal["right", "left"] = "right"
    name: str = Field("", max_length=160)
    values: list[Value] = Field(default_factory=list, max_length=80)
    parts: list[Part] = Field(default_factory=lambda: [Part(id="body", solid=Solid(kind="sphere", dims={"radius": 25.0}))], min_length=1, max_length=40)
    show: list[Id] | None = Field(None, max_length=40)  # 그릴 부품만(없으면 모두). 영상에서 부품을 따로 움직일 때
    resolution: int = Field(96, ge=32, le=220)          # 깎인 모양의 격자 칸 수(긴 쪽)

    @field_validator("values")
    @classmethod
    def _value_names(cls, values):
        seen = [v.name for v in values]
        if len(set(seen)) != len(seen):
            raise ValueError("value names must be unique")
        taken = {"x", "y", "z", "t", *expr.CONSTANTS, *expr.FUNCTIONS} & set(seen)
        if taken:
            raise ValueError(f"reserved value names: {', '.join(sorted(taken))}")
        return values

    @model_validator(mode="after")
    def _links(self):
        ids = [p.id for p in self.parts]
        if len(set(ids)) != len(ids):
            raise ValueError("part ids must be unique")
        for i, part in enumerate(self.parts):
            if part.coat and part.coat.of not in ids[:i]:
                raise ValueError(f"{part.id}: coat must name an earlier part")
        if self.show is not None and set(self.show) - set(ids):
            raise ValueError("show names unknown parts")
        return self

    def scope(self) -> dict[str, float]:
        return {v.name: v.value for v in self.values}
