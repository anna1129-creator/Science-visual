"""카이랄 구조 설정값. 길이는 모두 nm, 각도는 도(°). 장면에서는 1 단위 = 1 nm 로 그린다.

모양마다 '손잡이'(handedness, 원편광은 helicity)가 있고, 거울상으로 바꾸면 이 값만 뒤집는다.
값의 출처(Source)는 그 출처가 말하는 값(value)을 함께 적어, 지금 값이 출처와 다르면 화면이 알 수 있게 한다.
"""

from typing import Annotated, Literal, Union

from pydantic import Field

from app.composed.schema import Composed
from app.types import Strict

Hand = Literal["right", "left"]
Metal = Literal["Au", "Ag", "Pd", "Pt"]
NM = {"unit": "nm"}
DEG = {"unit": "deg"}


def nm(default: float, high: float, low: float = 0.0, allow_zero: bool = False):
    """nm 길이 칸."""
    if allow_zero:
        return Field(default, ge=low, le=high, allow_inf_nan=False, json_schema_extra=NM)
    return Field(default, gt=low, le=high, allow_inf_nan=False, json_schema_extra=NM)


class ParticleHelix(Strict):
    """나선을 따라 놓인 금속 나노입자(DNA 접기 나선 등). 입자 중심이 나선 위에 있다.

    입자 i 의 각도 = i · 2π · turns / (count − 1) (첫 입자와 마지막 입자를 포함), 높이 = 각도 / 2π · pitch.
    """

    model: Literal["particle_helix"] = "particle_helix"
    handedness: Hand = "right"
    material: Metal = "Au"
    particle_diameter: float = nm(10, 500)
    count: int = Field(9, ge=2, le=200)
    turns: float = Field(1.0, gt=0, le=20, allow_inf_nan=False, json_schema_extra={"unit": "turn"})
    helix_radius: float = nm(17, 5000)
    pitch: float = nm(57, 10000)
    scaffold_diameter: float = nm(16, 5000, allow_zero=True)


class Helicoid(Strict):
    """헬리코이드 나노입자의 형상 근사 모형(432 helicoid III 계열, Ha 외 JACS 2024 그림 1): 모서리가 둥근 정육면체를
    면마다 바람개비 틈 4개가 덩어리 4개로 나눈 입체.

    - 틈 중심선은 면 가운데 옆을 offset 만큼 비켜 지나간다(바람개비). 폭은 모서리 쪽 gap_width, 가운데 쪽은 60 %.
    - reach ≥ 1: 틈이 모서리에 닿는 곳에서 비스듬한 틈이 모서리를 건너 옆면 틈과 이어진다(논문의 '모서리마다 기울어진 틈').
    - twist(휨) · tilt(깊이 따라 도는 각)는 기본 0(그림 1 처럼 곧게). SEM 처럼 휘게 하려면 twist 를 올린다.
    - 여섯 면은 정육면체 회전으로만 옮겨 432(O) 점군을 가진다(거울 대칭 없음). 실제 입자의 고지수 면은 재현하지 않는다.
    - shell_shape: rounded = 바깥이 둥근 덩어리(논문 TEM 그림 2d · 3a 처럼 두꺼운 실리카), conformal = 입자 겉을 따라 같은 두께.
      어느 쪽이든 안쪽(입자와 닿는 면)은 입자 모양 그대로다.
    - core = hollow: 금속을 녹여 낸 실리카 주형(껍질 바깥면 + 입자 모양의 빈 속). 껍질 두께가 있어야 한다.
    """

    model: Literal["helicoid"] = "helicoid"
    handedness: Hand = "right"
    material: Metal = "Au"
    edge: float = nm(150, 2000)
    gap_width: float = nm(20, 500)
    gap_depth: float = nm(40, 500)
    twist: float = Field(0.0, ge=0, le=150, allow_inf_nan=False, json_schema_extra=DEG)
    tilt: float = Field(0.0, ge=0, le=80, allow_inf_nan=False, json_schema_extra=DEG)
    reach: float = Field(1.3, ge=0.6, le=1.6, allow_inf_nan=False, json_schema_extra={"unit": "half_edge"})
    offset: float = Field(0.14, ge=0, le=0.6, allow_inf_nan=False, json_schema_extra={"unit": "half_edge"})
    corner_radius: float = nm(14, 1000, allow_zero=True)
    shell_thickness: float = nm(0, 500, allow_zero=True)
    shell_shape: Literal["rounded", "conformal"] = "rounded"
    core: Literal["filled", "hollow"] = "filled"
    resolution: int = Field(80, ge=24, le=160)


class Nanocrystal(Strict):
    """손잡이 없는 나노결정(씨앗 · 중간 단계 모양): 구 · 정육면체 · 팔면체 · 마름모십이면체 · 육팔면체 · 막대.

    size 는 가로 전체 폭(구는 지름, 정육면체는 모서리, 팔면체 · 마름모십이면체는 꼭짓점에서 꼭짓점, 육팔면체는 바탕 정육면체 모서리,
    막대는 지름). 막대 길이 = size × aspect. 거울상이 같은 모양이라 handedness 는 결과를 바꾸지 않는다(형식을 맞추려고 둠).
    """

    model: Literal["nanocrystal"] = "nanocrystal"
    handedness: Hand = "right"
    material: Metal = "Au"
    shape: Literal["sphere", "cube", "octahedron", "rhombic_dodecahedron", "cuboctahedron", "rod"] = "octahedron"
    size: float = nm(40, 2000)
    corner_radius: float = nm(2, 500, allow_zero=True)
    aspect: float = Field(3.0, ge=1.0, le=20.0, allow_inf_nan=False, json_schema_extra={"unit": "ratio"})
    resolution: int = Field(72, ge=24, le=160)


class RodStack(Strict):
    """비틀린 나노막대 묶음(막대 쌍이면 Born–Kuhn 모형). 막대는 축(+Y)에 수직이고 하나 올라갈 때마다 twist 만큼 돈다."""

    model: Literal["rod_stack"] = "rod_stack"
    handedness: Hand = "right"
    material: Metal = "Au"
    rods: int = Field(2, ge=2, le=12)
    length: float = nm(100, 5000)
    diameter: float = nm(30, 2000)
    separation: float = nm(60, 5000)
    twist: float = Field(30.0, gt=0, lt=90, allow_inf_nan=False, json_schema_extra=DEG)


class Gammadion(Strict):
    """감마디온(팔이 꺾인 십자) 메타물질 배열. 평면은 XZ, 기판은 아래(−Y)."""

    model: Literal["gammadion"] = "gammadion"
    handedness: Hand = "right"
    material: Metal = "Au"
    arm_length: float = nm(300, 20000)
    bend_length: float = nm(150, 20000)
    width: float = nm(60, 5000)
    thickness: float = nm(40, 5000)
    period: float = nm(900, 50000)
    nx: int = Field(3, ge=1, le=20)
    ny: int = Field(3, ge=1, le=20)
    substrate_thickness: float = nm(50, 5000, allow_zero=True)


class HelixArray(Strict):
    """금속 나선 배열(나선 메타물질). 나선은 기판(−Y) 위에 +Y 로 선다."""

    model: Literal["helix_array"] = "helix_array"
    handedness: Hand = "right"
    material: Metal = "Au"
    radius: float = nm(250, 20000)
    pitch: float = nm(500, 20000)
    turns: float = Field(2.0, gt=0, le=20, allow_inf_nan=False, json_schema_extra={"unit": "turn"})
    wire_diameter: float = nm(100, 5000)
    period: float = nm(1000, 50000)
    nx: int = Field(3, ge=1, le=20)
    ny: int = Field(3, ge=1, le=20)
    substrate_thickness: float = nm(50, 5000, allow_zero=True)


class CissDevice(Strict):
    """CISS 측정 구조 개념도: 아래 전극 + 카이랄 분자층(나선) + 위 탐침 또는 전극.

    스핀 선호 방향은 분자 · 측정마다 달라 기본은 '정하지 않음'이고, 정하면 출처를 적게 한다.
    """

    model: Literal["ciss_device"] = "ciss_device"
    handedness: Hand = "right"
    molecule_length: float = nm(6.8, 1000)
    helix_radius: float = nm(1.0, 100)
    pitch: float = nm(3.4, 100)
    strand_diameter: float = nm(0.5, 50)
    spacing: float = nm(3.0, 1000)
    columns: int = Field(4, ge=1, le=12)
    electrode_thickness: float = nm(2.0, 1000)
    probe: Literal["tip", "electrode", "none"] = "tip"
    preferred_spin: Literal["unset", "parallel", "antiparallel"] = "unset"


class CplBeam(Strict):
    """원편광 빛: 한 순간 전기장 벡터들과 그 끝이 그리는 나선. 진행 방향은 +Z.

    E(z) = A [x̂ cos(kz + φ) − h ŷ sin(kz + φ)], h = +1(양의 헬리시티) / −1. 시간이 지나면 φ → φ − ωt.
    양의 헬리시티 = 관측자(받는 쪽) 기준 왼원편광 = 광원 기준(IEEE) 오른원편광. 한 순간 전기장 끝은 왼손 나선.
    """

    model: Literal["cpl_beam"] = "cpl_beam"
    helicity: Literal["positive", "negative"] = "positive"
    wavelength: float = nm(520, 100000)
    periods: float = Field(3.0, gt=0, le=20, allow_inf_nan=False, json_schema_extra={"unit": "wavelength"})
    amplitude: float = nm(60, 100000)
    phase: float = Field(0.0, ge=-360, le=360, allow_inf_nan=False, json_schema_extra=DEG)
    arrows_per_wavelength: int = Field(16, ge=4, le=48)


ChiralStructure = Annotated[
    Union[ParticleHelix, Helicoid, Nanocrystal, RodStack, Gammadion, HelixArray, CissDevice, CplBeam, Composed],
    Field(discriminator="model"),
]
MODELS = {m.model_fields["model"].default: m for m in (ParticleHelix, Helicoid, Nanocrystal, RodStack, Gammadion, HelixArray, CissDevice, CplBeam, Composed)}
HAND_FIELD = {name: ("helicity" if name == "cpl_beam" else "handedness") for name in MODELS}
HAND_VALUES = {"handedness": ("right", "left"), "helicity": ("positive", "negative")}
CONCEPTUAL = {"ciss_device", "cpl_beam"}
APPROXIMATE = {"helicoid"}


class Source(Strict):
    """값 하나의 출처. value 는 그 출처가 말하는 값(지금 값과 다르면 화면이 알린다).

    kind: preset(견본, 논문 문장 인용) · paper(사용자가 논문에서 옮김) · estimate(그림에서 읽은 추정값) · user(직접 정함)
    · unstated(그 문헌에 적혀 있지 않아 기본값을 씀).
    """

    kind: Literal["preset", "paper", "estimate", "user", "unstated"]
    value: float | int | str | bool | None = None
    label: str | None = Field(None, max_length=300)
    page: int | None = Field(None, ge=1, le=100_000)
    quote: str | None = Field(None, max_length=1500)
    note: str | None = Field(None, max_length=500)


MAX_SOURCES = 40
