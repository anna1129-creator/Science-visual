from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.analysis.params import AnalysisParams
from app.projects.scene import COLOR_MAPS, ID_PATTERN, Color, Scene
from app.types import Component, Strict, VariableKey

ColorMap = Literal[COLOR_MAPS]


class AddDataset(Strict):
    """데이터를 장면에 넣고 변수로 색칠."""

    type: Literal["add_dataset"]
    dataset_id: int
    variable: VariableKey | None = None
    component: Component = None
    color_map: ColorMap | None = None


class SetDisplay(Strict):
    """장면 물체의 화면 설정 바꾸기(계산 없음)."""

    type: Literal["set_display"]
    object_id: str = Field(pattern=ID_PATTERN)
    variable: VariableKey | None = None
    component: Component = None
    color_map: ColorMap | None = None


class AddAnalysis(Strict):
    """계산 물체 넣기(서버가 VTK 로 계산)."""

    type: Literal["add_analysis"]
    dataset_id: int
    params: AnalysisParams
    variable: VariableKey | None = None
    component: Component = None
    color_map: ColorMap | None = None


class SetView(Strict):
    """배경 · 그리드 · 축."""

    type: Literal["set_view"]
    background: Color | None = None
    grid: bool | None = None
    axes: bool | None = None


class CameraAction(Strict):
    """보기 방향."""

    type: Literal["camera"]
    preset: Literal["front", "side", "top", "perspective", "iso", "fit"]


class StyleAction(Strict):
    """스타일 프리셋."""

    type: Literal["style"]
    name: Literal["paper", "presentation", "cinematic"]


class OutliersAction(Strict):
    """이상값 확인(서버가 원본 통계로 계산)."""

    type: Literal["outliers"]
    dataset_id: int
    variable: VariableKey
    component: Literal["magnitude"] | Annotated[int, Field(ge=0, le=8)] = "magnitude"


Action = Annotated[
    AddDataset | SetDisplay | AddAnalysis | SetView | CameraAction | StyleAction | OutliersAction,
    Field(discriminator="type"),
]


class Note(BaseModel):
    """화면이 번역할 안내(코드 + 값)."""

    code: str
    params: dict = Field(default_factory=dict)


class Plan(BaseModel):
    """실행 계획. 적용은 사용자가 확인한 뒤 화면이 한다."""

    planner: Literal["rules"]
    text: str
    actions: list[Action]
    notes: list[Note]


class AssistantIn(BaseModel):
    """명령 한 줄과 지금 장면."""

    text: str = Field(min_length=1, max_length=500)
    selected_object_id: str | None = Field(None, pattern=ID_PATTERN)
    scene: Scene
