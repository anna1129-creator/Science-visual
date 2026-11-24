from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.types import Strict

ID = r"^[A-Za-z0-9_-]{1,64}$"
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Fraction = Annotated[float, Field(ge=0, le=1)]
Text = Annotated[str, Field(max_length=200)]


class Annotation(Strict):
    """패널 위 표시. 좌표는 패널 이미지의 비율(0~1, 왼쪽 위가 0)."""

    kind: Literal["text", "label", "arrow", "measure"]
    x: Fraction
    y: Fraction
    x2: Fraction | None = None
    y2: Fraction | None = None
    text: Text = ""
    color: Color = "#ffffff"

    @model_validator(mode="after")
    def _ends(self):
        """화살표 · 길이 재기는 끝점이 있어야 한다."""
        if self.kind in ("arrow", "measure") and (self.x2 is None or self.y2 is None):
            raise ValueError("arrow and measure need an end point")
        return self


class ScaleBar(Strict):
    """축척 막대. 길이는 장면 단위(정사영 렌더 · 픽셀 크기를 아는 이미지에서만 그린다)."""

    show: bool = False
    length: float = Field(1.0, gt=0, le=1e12)
    unit: Annotated[str, Field(max_length=20)] = ""
    position: Literal["lower right", "lower left", "upper right", "upper left"] = "lower right"
    color: Color = "#ffffff"


class ColorBarSpec(Strict):
    """색 막대. 렌더에 기록된 물체의 색 지도 · 범위 · 단위를 그대로 쓴다."""

    show: bool = False
    object_id: Annotated[str, Field(pattern=ID)] | None = None
    label: Annotated[str, Field(max_length=120)] | None = None
    orientation: Literal["vertical", "horizontal"] = "vertical"


class PanelSource(Strict):
    """패널 그림: 비어 있음 · 서버 렌더(한 장) · 올린 이미지."""

    kind: Literal["empty", "render", "image"] = "empty"
    render_id: int | None = Field(None, ge=1)
    asset_id: int | None = Field(None, ge=1)
    pixel_size: float | None = Field(None, gt=0, le=1e12)
    unit: Annotated[str, Field(max_length=20)] | None = None

    @model_validator(mode="after")
    def _ids(self):
        """종류에 맞는 번호가 있어야 한다."""
        if self.kind == "render" and self.render_id is None:
            raise ValueError("render panel needs render_id")
        if self.kind == "image" and self.asset_id is None:
            raise ValueError("image panel needs asset_id")
        return self


class Panel(Strict):
    """패널 하나(A · B · C …)."""

    id: Annotated[str, Field(pattern=ID)]
    label: Annotated[str, Field(max_length=4)] = ""
    title: Text = ""
    source: PanelSource = PanelSource()
    colorbar: ColorBarSpec = ColorBarSpec()
    scale_bar: ScaleBar = ScaleBar()
    annotations: list[Annotation] = Field(default_factory=list, max_length=100)
    x_label: Annotated[str, Field(max_length=100)] = ""
    y_label: Annotated[str, Field(max_length=100)] = ""


class LegendItem(Strict):
    """범례 한 줄."""

    label: Annotated[str, Field(min_length=1, max_length=100)]
    color: Color = "#4c9aff"
    kind: Literal["patch", "line", "marker"] = "patch"


class FigureSpec(Strict):
    """그림 전체. 크기는 mm(학술지 기준: 한 단 약 85 mm, 두 단 약 180 mm)."""

    width_mm: float = Field(180, ge=20, le=500)
    height_mm: float = Field(120, ge=20, le=500)
    dpi: int = Field(300, ge=72, le=1200)
    rows: int = Field(1, ge=1, le=4)
    cols: int = Field(1, ge=1, le=4)
    font_pt: float = Field(8, ge=4, le=24)
    background: Color = "#ffffff"
    text_color: Color = "#000000"
    panels: list[Panel] = Field(default_factory=list, max_length=16)
    legend: list[LegendItem] = Field(default_factory=list, max_length=20)
    legend_position: Literal["bottom", "right", "none"] = "bottom"

    @model_validator(mode="after")
    def _panels(self):
        """패널 수는 칸 수 이하, 아이디는 겹치지 않게."""
        if len(self.panels) > self.rows * self.cols:
            raise ValueError("more panels than grid cells")
        ids = [p.id for p in self.panels]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate panel id")
        return self


class FigureIn(BaseModel):
    """새 그림 · 고치기."""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    spec: FigureSpec = FigureSpec()


class FigureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    spec: dict
    created_at: datetime
    updated_at: datetime


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    filename: str
    size: int
    width: int
    height: int
    created_at: datetime


class PreviewOut(BaseModel):
    """미리 보기 PNG(base64)와 패널 위치(그림 비율, 왼쪽 위가 0), 경고."""

    image: str
    width: int
    height: int
    panels: list[dict]
    warnings: list[dict]
