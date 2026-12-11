"""그림 파일 편집 사양: 원본 + 편집 목록(ops) + 전체 보정(adjust) + 위에 얹는 레이어(layers).

좌표는 모두 픽셀(왼쪽 위가 0, 아래로 y 증가).
- ops 는 순서대로 적용한다. 각 op 의 좌표는 "그 op 직전의 그림" 기준이다.
- adjust(밝기 · 대비 · 감마 · 흑백)는 ops 뒤에 그림 전체에 같게 적용한다.
- layers 는 마지막 그림 위에 얹는다(글자 · 도형은 SVG · PDF 에서 벡터로 남는다).
- 부분 보정(region_adjust · erase · clone)은 제출처가 정해지면 내보낼 수 없다(이미지 무결성).
"""

from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.types import Strict

ID = r"^[A-Za-z0-9_-]{1,64}$"
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Px = Annotated[float, Field(ge=-100_000, le=100_000)]
Size = Annotated[float, Field(gt=0, le=100_000)]
Tone = Annotated[float, Field(ge=-100, le=100)]
Opacity = Annotated[float, Field(ge=0, le=1)]

PARTIAL_OPS = ("region_adjust", "erase", "clone")

# 그림 종류(학술지 규정이 종류마다 다르다, docs/EDIT_PLAN.md 5장)
# - research_image: 현미경 · 젤 · 사진처럼 측정 결과 그대로인 그림 → 제출처가 있으면 부분 보정 잠금
# - chart: 데이터로 그린 그래프(이미지로 받은 것) → 부분 보정은 데이터를 바꾸는 것이라 잠금
# - illustration: 직접 그린 모식도 · 개념도 → 손으로 하는 편집은 모두 자유(생성형 AI 그림은 별도 규정)
CONTENT_KINDS = ("research_image", "chart", "illustration")
LOCKED_CONTENT = ("research_image", "chart")


class Crop(Strict):
    kind: Literal["crop"]
    x: Px
    y: Px
    w: Size
    h: Size


class Rotate(Strict):
    """시계 방향 90° × turns."""

    kind: Literal["rotate"]
    turns: Literal[1, 2, 3]


class Flip(Strict):
    """h: 좌우 뒤집기, v: 위아래 뒤집기."""

    kind: Literal["flip"]
    axis: Literal["h", "v"]


class RegionAdjust(Strict):
    """부분 보정: 네모 안만 밝기 · 대비."""

    kind: Literal["region_adjust"]
    x: Px
    y: Px
    w: Size
    h: Size
    brightness: Tone = 0
    contrast: Tone = 0


class Erase(Strict):
    """부분 보정: 네모 안을 한 색으로 칠함."""

    kind: Literal["erase"]
    x: Px
    y: Px
    w: Size
    h: Size
    color: Color = "#ffffff"


class Clone(Strict):
    """부분 보정: 네모(x, y, w, h)를 (dx, dy) 자리에 복사."""

    kind: Literal["clone"]
    x: Px
    y: Px
    w: Size
    h: Size
    dx: Px
    dy: Px


class Pad(Strict):
    """여백 더하기(캔버스 크기 늘리기): 네 쪽에 픽셀을 붙이고 한 색으로 칠함. 원래 픽셀은 그대로."""

    kind: Literal["pad"]
    top: Annotated[int, Field(ge=0, le=20000)] = 0
    right: Annotated[int, Field(ge=0, le=20000)] = 0
    bottom: Annotated[int, Field(ge=0, le=20000)] = 0
    left: Annotated[int, Field(ge=0, le=20000)] = 0
    color: Color = "#ffffff"


Op = Annotated[Union[Crop, Rotate, Flip, Pad, RegionAdjust, Erase, Clone], Field(discriminator="kind")]

# 형광 사진 단색(밝기 × 색). 값은 화면 pixels.ts 와 같게.
TINTS = {"green": "#00ff00", "magenta": "#ff00ff", "red": "#ff0000", "blue": "#0000ff", "cyan": "#00ffff", "yellow": "#ffff00"}


class Adjust(Strict):
    """그림 전체에 같게 적용하는 보정(학술지에서 허용되는 선형 · 전체 보정)."""

    black: Annotated[int, Field(ge=0, le=254)] = 0  # 레벨: 이 값 이하는 검정
    white: Annotated[int, Field(ge=1, le=255)] = 255  # 레벨: 이 값 이상은 흰색
    brightness: Tone = 0
    contrast: Tone = 0
    gamma: float = Field(1.0, ge=0.2, le=5)
    saturation: Tone = 0
    grayscale: bool = False
    invert: bool = False
    tint: Literal["none", "green", "magenta", "red", "blue", "cyan", "yellow"] = "none"

    @model_validator(mode="after")
    def _levels(self):
        if self.black >= self.white:
            raise ValueError("black must be below white")
        return self


class LayerBase(Strict):
    id: Annotated[str, Field(pattern=ID)]
    name: Annotated[str, Field(max_length=60)] = ""
    visible: bool = True
    locked: bool = False  # 캔버스에서 고르거나 옮기지 못하게
    opacity: Opacity = 1


class TextLayer(LayerBase):
    """글자. (x, y) 는 글자 상자의 왼쪽 위, size 는 글자 높이(픽셀)."""

    kind: Literal["text"]
    x: Px
    y: Px
    text: Annotated[str, Field(min_length=1, max_length=500)]
    size: Annotated[float, Field(ge=4, le=2000)] = 48
    color: Color = "#000000"
    bold: bool = False
    italic: bool = False
    font: Literal["sans", "arial", "serif"] = "sans"
    background: Color | None = None  # 글자 뒤 상자 색


class LineLayer(LayerBase):
    """선 · 화살표(head 가 있으면 끝(x2, y2)에 화살촉)."""

    kind: Literal["line", "arrow"]
    x1: Px
    y1: Px
    x2: Px
    y2: Px
    color: Color = "#000000"
    width: Annotated[float, Field(gt=0, le=500)] = 4
    head: Annotated[float, Field(ge=0, le=1000)] = 20
    dash: bool = False
    both: bool = False  # 화살표: 양쪽 끝에 화살촉


class BoxLayer(LayerBase):
    """네모 · 동그라미(상자 안에 맞춘 타원)."""

    kind: Literal["rect", "ellipse"]
    x: Px
    y: Px
    w: Size
    h: Size
    color: Color = "#000000"
    width: Annotated[float, Field(ge=0, le=500)] = 4
    fill: Color | None = None


class ScaleBarLayer(LayerBase):
    """축척 막대. 길이는 보정(calibration) 단위. (x, y) 는 막대의 왼쪽 아래."""

    kind: Literal["scale_bar"]
    x: Px
    y: Px
    length: Size
    thickness: Annotated[float, Field(gt=0, le=1000)] = 12
    color: Color = "#ffffff"
    label_size: Annotated[float, Field(ge=4, le=2000)] = 40
    show_label: bool = True


class InsetLayer(LayerBase):
    """확대 삽입: 그림의 네모(sx, sy, sw, sh)를 (x, y) 자리에 폭 w 로 크게(가장 가까운 픽셀, 다시 계산 없음). 원래 자리에 네모 표시."""

    kind: Literal["inset"]
    sx: Px
    sy: Px
    sw: Size
    sh: Size
    x: Px
    y: Px
    w: Size
    color: Color = "#ffffff"
    width: Annotated[float, Field(ge=0, le=500)] = 3
    show_source: bool = True


Layer = Annotated[Union[TextLayer, LineLayer, BoxLayer, ScaleBarLayer, InsetLayer], Field(discriminator="kind")]


class Calibration(Strict):
    """한 픽셀이 실제 몇 unit 인지(사용자가 적거나 그림 속 축척을 재서 정함). 짐작하지 않는다."""

    pixel_size: Annotated[float, Field(gt=0, le=1e12)]
    unit: Annotated[str, Field(min_length=1, max_length=20)]


class ImageEditSpec(Strict):
    content: Literal["research_image", "chart", "illustration"] = "research_image"
    ops: list[Op] = Field(default_factory=list, max_length=300)
    adjust: Adjust = Adjust()
    layers: list[Layer] = Field(default_factory=list, max_length=300)
    calibration: Calibration | None = None
    dpi: int = Field(300, ge=72, le=1200)


class ImageDocIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    asset_id: int = Field(ge=1)


class ImageDocSave(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    spec: ImageEditSpec


class ImageDocOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    asset_id: int
    name: str
    spec: dict
    created_at: datetime
    updated_at: datetime
