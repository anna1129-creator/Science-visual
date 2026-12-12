"""줄거리(storyboard): 논문 한 편을 영상으로 옮기는 공통 형식. Claude 가 PDF 를 읽고 이 형식으로 내놓고, 사람이 고친 뒤 장면을 만든다.

- subject: 주인공 구조(카이랄 모형 · 금속 · 손잡이 · 값들). 값마다 근거(쪽 · 인용 · 종류)를 함께 적는다.
- shots: 장면 순서. 종류(kind)는 정해진 동작만 쓴다 — 지어낸 동작은 받지 않는다.
- 시간 · 카메라 · 연출은 모식도이고, 모양 값만 논문에서 온다(note 에 적어 영상 마지막 자막에 넣는다).
"""

import zlib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.composed.schema import Composed

Model = Literal["helicoid", "particle_helix", "rod_stack", "gammadion", "helix_array", "composed"]
Metal = Literal["Au", "Ag", "Pd", "Pt"]
ShotKind = Literal[
    "intro",               # 주인공 구조를 보여 줌
    "coat",                # 껍질(실리카 등)이 덮임 — 헬리코이드만
    "etch_to_seed",        # 안의 금속이 바깥부터 녹아 둥근 씨앗만 남음 — coat 뒤
    "grow_fill",           # 씨앗에서 금속이 자라 주형 안을 채움 — etch_to_seed 뒤
    "remove_shell",        # 껍질 제거 — coat 뒤
    "compare_materials",   # 같은 모양을 여러 금속으로 나란히
    "compare_handedness",  # 오른손 · 왼손을 나란히(거울상)
    "grow_stages",         # 단계마다 모양이 바뀜(씨앗 구 → 팔면체 → … → 주인공). stages 에 모양 · 크기
    "size_series",         # 같은 모양을 크기만 바꿔 나란히(sizes, nm). 실제 크기 비율 그대로
    "compare_variants",    # 조건이 다른 결과를 나란히(variants: 손잡이 · 금속 · 크기 중 바뀐 것과 이름)
    "add_parts",           # 조립 구조: parts 에 적은 부품들이 차례로 나타남(층 쌓기 · 붙이기)
    "remove_parts",        # 조립 구조: 부품이 사라짐(주형 제거 · 식각 · 박리)
    "show_parts",          # 조립 구조: parts 에 적은 부품들만 있는 상태로 바뀜(씨앗 → 중간 모양 → 완성처럼 단계마다 모습이 다를 때)
    "vary",                # 조립 구조: 값 하나(vary_name)를 바꾼 모양들을 나란히(vary_values)
    "note",                # 모양 변화 없이 자막만(예: 다공화, 측정 결과 설명)
]
StageShape = Literal["sphere", "cube", "octahedron", "rhombic_dodecahedron", "cuboctahedron", "rod", "final"]
SHELL_SHOTS = ("coat", "etch_to_seed", "grow_fill", "remove_shell")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Param(Strict):
    """구조 값 하나와 근거."""

    name: str = Field(min_length=1, max_length=40)
    value: float
    basis: Literal["stated_in_text", "measured_from_figure", "assumed"] = "assumed"
    page: int | None = Field(None, ge=1, le=10000)
    quote: str = Field("", max_length=600)


class Subject(Strict):
    model: Model
    material: Metal = "Au"
    handedness: Literal["right", "left"] = "right"
    params: list[Param] = Field(default_factory=list, max_length=30)
    composed: Composed | None = None  # model = composed 일 때 부품으로 조립한 구조(값의 근거는 그 안의 values 에)

    @model_validator(mode="after")
    def _has_structure(self):
        if self.model == "composed" and self.composed is None:
            raise ValueError("composed subject needs its structure")
        return self


class Stage(Strict):
    """grow_stages 의 한 단계: 모양과 크기(nm, 가로 전체 폭). final = 주인공 구조(크기를 주면 그 크기로 같은 비율 확대 · 축소)."""

    shape: StageShape
    size: float | None = Field(None, gt=0, le=5000)


class Variant(Strict):
    """compare_variants 의 한 결과: 바뀐 것만 적는다(나머지는 주인공 그대로)."""

    label: str = Field(min_length=1, max_length=60)
    handedness: Literal["right", "left"] | None = None
    material: Metal | None = None
    size: float | None = Field(None, gt=0, le=5000)


class Shot(Strict):
    kind: ShotKind
    duration: float = Field(3.0, ge=1.0, le=30.0)
    title: str = Field(min_length=1, max_length=120)
    subtitle: str = Field("", max_length=240)
    metal: Metal | None = None          # grow_fill 의 금속
    metals: list[Metal] = Field(default_factory=list, max_length=4)  # compare_materials
    amount: float | None = Field(None, gt=0, le=5000)  # coat: 껍질 두께(nm), etch_to_seed: 씨앗 반지름(nm)
    stages: list[Stage] = Field(default_factory=list, max_length=6)  # grow_stages
    sizes: list[float] = Field(default_factory=list, max_length=5)  # size_series(nm)
    variants: list[Variant] = Field(default_factory=list, max_length=4)  # compare_variants
    parts: list[str] = Field(default_factory=list, max_length=20)  # add_parts · remove_parts · show_parts
    vary_name: str = Field("", max_length=40)  # vary: 바꿀 값 이름
    vary_values: list[float] = Field(default_factory=list, max_length=5)
    page: int | None = Field(None, ge=1, le=10000)
    quote: str = Field("", max_length=600)


Style = Literal["structure", "scientific", "cinematic"]
# 다큐 배경 틀(시네마틱 · AI 영상): 넷 다 검정 바탕에 빛만 다름. AI 가 논문 분위기에 맞춰 고르고, 없으면 제목으로 정한다(영상마다 다르게).
Palette = Literal["doc_ink", "doc_slate", "doc_ember", "doc_moon"]
PALETTES: tuple[str, ...] = ("doc_ink", "doc_slate", "doc_ember", "doc_moon")


class Storyboard(Strict):
    """style: 영상 방향 — structure(분자 · 나노구조 3D: 스튜디오 빛 · 한 바퀴 돌기 · 축척 막대),
    scientific(과학 시각화: 밝은 배경 · 장면마다 고정 시점 · 축척 막대), cinematic(시네마틱: 크레인 · 궤도 카메라 · 빛 움직임 · 입자 · 전환)."""

    style: Style = "cinematic"
    title: str = Field(min_length=1, max_length=160)
    reference: str = Field("", max_length=300)
    subject: Subject
    shots: list[Shot] = Field(min_length=1, max_length=20)
    note: str = Field("Schematic: timing, camera and lighting are not from the paper.", max_length=240)
    palette: Palette | None = None


def palette_of(sb: Storyboard) -> str:
    """고른 틀, 없으면 제목에서 정한 틀(같은 제목은 늘 같은 틀)."""
    return sb.palette or PALETTES[zlib.crc32(sb.title.encode("utf-8")) % len(PALETTES)]
