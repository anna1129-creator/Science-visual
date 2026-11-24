from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.projects.graph import Graph
from app.projects.scene import COLOR_MAPS, Material, View
from app.projects.schemas import Name
from app.types import Strict


class DisplayPreset(Strict):
    """화면 설정 프리셋(색 지도 · 크기 · 겉모습). 값 범위는 데이터마다 달라 넣지 않는다."""

    color_map: Literal[COLOR_MAPS] = "viridis"
    point_size: float = Field(3.0, ge=0.5, le=50)
    line_width: float = Field(2.0, ge=0.5, le=20)
    glyph_scale: float = Field(1.0, gt=0, le=1000)
    opacity: float = Field(1.0, ge=0, le=1)
    wireframe: bool = False
    material: Material = Material()


class StylePreset(Strict):
    """장면 스타일 프리셋(배경 · 그리드 · 축)."""

    view: View


class DisplayIn(BaseModel):
    """화면 설정 프리셋 저장."""

    kind: Literal["display"]
    name: Name
    data: DisplayPreset


class StyleIn(BaseModel):
    """스타일 프리셋 저장."""

    kind: Literal["style"]
    name: Name
    data: StylePreset


class GraphIn(BaseModel):
    """다시 쓸 노드 묶음 저장."""

    kind: Literal["graph"]
    name: Name
    data: Graph


PresetIn = Annotated[DisplayIn | StyleIn | GraphIn, Field(discriminator="kind")]


class PresetOut(BaseModel):
    """저장된 프리셋."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    name: str
    data: dict
    created_at: datetime
