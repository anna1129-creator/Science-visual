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

from app.imageedit import pathdata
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
    group: Annotated[str, Field(pattern=ID)] | None = None  # 같은 묶음은 같이 골라지고 같이 움직인다
    scene: Annotated[str, Field(pattern=ID)] | None = None  # 어느 장면의 요소인지(없으면 그림 전체의 것: 제목 · 장면 사이 화살표)
    adjust: Adjust | None = None  # 이 요소에만 적용하는 보정(사진은 픽셀에, 선 · 도형 · 글자는 색에)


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
    rotation: Annotated[float, Field(ge=-360, le=360)] = 0  # (x, y) 를 중심으로 시계 방향 각도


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


MAX_PATH_TOTAL = 4_000_000  # 모든 패스 d 글자 수 합
PATH_D = r"^[MLCZ0-9eE.+\- ]*$"


class PathLayer(LayerBase):
    """자유 모양(패스). d 는 절대 좌표 M · L · C · Z 만(논문 그림에서 꺼낸 선 · 도형, 펜 · 도형 도구로 그린 것)."""

    kind: Literal["path"]
    d: Annotated[str, Field(min_length=1, max_length=100_000, pattern=PATH_D)]
    color: Color = "#000000"
    width: Annotated[float, Field(ge=0, le=500)] = 4
    fill: Color | None = None
    dash: bool = False

    @model_validator(mode="after")
    def _d(self):
        pathdata.parse(self.d)
        return self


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


class TextLook(Strict):
    """사진에서 떼어 낸 글자 줄: 무슨 글자인지는 모르고, 다시 칠 때 쓸 크기 · 굵기 · 색만 안다."""

    size: Annotated[float, Field(ge=1, le=5000)]
    bold: bool = False
    color: Color = "#000000"
    caption: bool = False  # 장면 제목으로 쓸 글자(물체의 이름)


class ImageLayer(LayerBase):
    """그림 조각: 논문 그림 속 사진(photo) · 그러데이션(shade) · 점이 너무 많은 부분(points) · 모양으로 자를 수 없는 요소(shape).
    픽셀은 보관한 PNG(src = 해시)이고, 여기에는 놓는 자리만 있다."""

    kind: Literal["image"]
    src: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    role: Literal["photo", "shade", "points", "shape"] = "photo"
    x: Px
    y: Px
    w: Size
    h: Size
    rotation: Annotated[float, Field(ge=-360, le=360)] = 0  # 가운데를 중심으로 시계 방향 각도
    flip_h: bool = False
    flip_v: bool = False
    look: TextLook | None = None  # 글자 줄이면 다시 칠 때 쓸 모양


Layer = Annotated[Union[TextLayer, LineLayer, BoxLayer, PathLayer, ScaleBarLayer, InsetLayer, ImageLayer], Field(discriminator="kind")]


class Link(Strict):
    """요소 사이 연결: from 의 한 점(선 시작 · 끝, 또는 가운데)이 to 의 상자 안 (fx, fy) 비율 자리에 붙는다.
    follow 는 대상이 움직이면 따라가고, stay 는 남아서 어긋나면 화면에서 끊어짐 경고. 내보내기에는 영향 없음."""

    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    id: Annotated[str, Field(pattern=ID)]
    from_: Annotated[str, Field(pattern=ID, alias="from")]
    to: Annotated[str, Field(pattern=ID)]
    end: Literal["start", "end", "all"] = "all"
    fx: Annotated[float, Field(ge=-1000, le=1000)] = 0.5
    fy: Annotated[float, Field(ge=-1000, le=1000)] = 0.5
    mode: Literal["follow", "stay"] = "follow"


class Calibration(Strict):
    """한 픽셀이 실제 몇 unit 인지(사용자가 적거나 그림 속 축척을 재서 정함). 짐작하지 않는다."""

    pixel_size: Annotated[float, Field(gt=0, le=1e12)]
    unit: Annotated[str, Field(min_length=1, max_length=20)]


class Origin(Strict):
    """논문 그림에서 가져온 문서의 출처: 원본과 나란히 보고, 무엇을 그대로 옮기지 못했는지 알리려고 적어 둔다."""

    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    page: Annotated[int, Field(ge=0, le=10_000)] = 0
    region: Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=4, max_length=4)] | None = None
    points: Annotated[int, Field(ge=0)] = 0  # 그림 조각으로 만든 작은 모양 수
    traced: Annotated[int, Field(ge=0)] = 0  # 어떤 글자인지 몰라 모양으로 가져온 글자 수
    skipped: Annotated[int, Field(ge=0)] = 0  # 읽지 못한 요소 수
    truncated: Annotated[int, Field(ge=0)] = 0  # 너무 많아 넣지 못한 요소 수
    checked: bool = False  # 사용자가 안내를 닫았는지


class PaperSource(Strict):
    """읽은 논문에서 그린 그림: 어느 논문의 어느 읽기인지."""

    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    read_id: Annotated[str, Field(pattern=r"^[0-9]{14}_[0-9a-f]{6}$")]


class SceneArt(Strict):
    """장면 속 그림 하나를 다시 그릴 때 쓰는 값. 그림을 이루는 요소들은 group 으로 찾는다."""

    group: Annotated[str, Field(pattern=ID)]
    name: Annotated[str, Field(max_length=60)] = ""
    x: Px
    y: Px
    r: Size
    box: Annotated[list[Px], Field(min_length=4, max_length=4)] | None = None  # 그렸을 때 차지한 상자(x, y, 폭, 높이): 사용자가 옮기거나 키웠는지 견준다
    half: Annotated[float, Field(gt=0, le=1e12)] | None = None  # 같은 축척으로 나란히 놓은 그림의 반폭
    alone: bool = False  # 자기 크기에 맞춰 크게(구조 그림)
    shape: Literal["sphere", "cluster", "octahedron", "cube", "rod", "rhombic_dodecahedron", "cuboctahedron", "subject"] | None = None
    metal: Literal["Au", "Ag", "Pd", "Pt", "Cu"] | None = None  # 조립 구조에서는 바꾼 금속(없으면 그대로)
    shell: bool = False
    porous: bool = False
    cavity: bool = False
    seed: bool = False
    vessel: Annotated[str, Field(pattern=r"^[a-z_]{0,30}$")] = ""  # 부품이나 입자 대신 그리는 기구
    parts: Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=60)] = []
    hand: Literal["left", "right"] = "right"
    values: dict[Annotated[str, Field(max_length=64)], float] = {}
    yaw: Annotated[float, Field(ge=-180, le=180)] | None = None  # 보는 방향(없으면 처음 방향)
    pitch: Annotated[float, Field(ge=-90, le=90)] | None = None


class Scene(Strict):
    """그림 속 장면 하나(단계 한 칸 · 구조 · 비교 …). 요소들은 layer.scene 으로 이어진다. 내보내기에는 영향 없음."""

    id: Annotated[str, Field(pattern=ID)]
    name: Annotated[str, Field(max_length=120)] = ""
    kind: Literal["step", "structure", "comparison", "area"] = "area"
    x: Px
    y: Px
    w: Size
    h: Size
    chain: bool = False  # 한 줄로 이어진 단계: 순서를 바꾸거나 빼면 뒤 장면이 자리를 채운다
    arts: Annotated[list[SceneArt], Field(max_length=12)] = []


class PageSet(Strict):
    """장면마다 따로 만든 그림: 어느 그림(of)의 몇째 장면에서 나왔는지. 화면에서 서로 오갈 때만 쓴다."""

    of: Annotated[int, Field(ge=1)]
    index: Annotated[int, Field(ge=1, le=200)]
    name: Annotated[str, Field(max_length=120)] = ""


class ImageEditSpec(Strict):
    content: Literal["research_image", "chart", "illustration"] = "research_image"
    ops: list[Op] = Field(default_factory=list, max_length=300)
    adjust: Adjust = Adjust()
    layers: list[Layer] = Field(default_factory=list, max_length=3000)
    links: list[Link] = Field(default_factory=list, max_length=6000)
    calibration: Calibration | None = None
    dpi: int = Field(300, ge=72, le=1200)
    origin: Origin | None = None
    paper: PaperSource | None = None
    scenes: list[Scene] = Field(default_factory=list, max_length=200)
    set: PageSet | None = None

    @model_validator(mode="after")
    def _size(self):
        if sum(len(layer.d) for layer in self.layers if isinstance(layer, PathLayer)) > MAX_PATH_TOTAL:
            raise ValueError("paths too large")
        return self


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
