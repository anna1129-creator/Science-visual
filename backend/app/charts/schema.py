"""그래프 사양(데이터 시각화 스튜디오). 장면(scene.charts)에 저장되는 보기 설정이고, 원본 표는 바꾸지 않는다.

- 거르기(filters)는 그릴 때 사본에만 적용하고, 단계마다 남은 행 수를 기록해 보여 준다(변환 기록).
- 축 이름 · 단위 · 범례 · 제목은 모두 켜고 끌 수 있고 글을 바꿀 수 있다.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ChartKind = Literal["line", "scatter", "bar", "histogram", "box"]
HEX = r"^#[0-9a-fA-F]{6}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChartSeries(Strict):
    y: str = Field(min_length=1, max_length=200)
    label: str = Field("", max_length=120)
    color: str = Field("#4fb3ff", pattern=HEX)
    error: str | None = Field(None, max_length=200)  # 오차 막대로 쓸 열(그 열의 값을 ± 로)
    visible: bool = True


class ChartFilter(Strict):
    column: str = Field(min_length=1, max_length=200)
    op: Literal[">", ">=", "<", "<=", "==", "!="]
    value: float | str


class ChartTexts(Strict):
    title: str = Field("", max_length=200)
    title_on: bool = True
    x_label: str = Field("", max_length=200)  # 비우면 열 이름 + 단위
    y_label: str = Field("", max_length=200)
    axis_labels_on: bool = True
    legend_on: bool = True
    legend_position: Literal["upper right", "upper left", "lower right", "lower left", "outside"] = "upper right"
    caption: str = Field("", max_length=400)
    caption_on: bool = False


class ChartStyle(Strict):
    theme: Literal["light", "dark"] = "light"
    font_size: float = Field(12.0, ge=6, le=40)
    grid: bool = True
    line_width: float = Field(2.0, gt=0, le=10)
    marker_size: float = Field(6.0, gt=0, le=40)
    bins: int = Field(30, ge=2, le=500)  # 히스토그램


class ChartStats(Strict):
    mean_line: bool = False  # 첫 시리즈의 평균선
    fit: Literal["none", "linear"] = "none"  # 첫 시리즈의 직선 맞춤(기울기 · 절편 · R²)


class ChartAnimate(Strict):
    enabled: bool = False
    seconds: float = Field(6.0, ge=1, le=120)  # x 순서대로 점이 나타나는 영상


class ChartSpec(Strict):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    table_id: str = Field(pattern=r"^[0-9a-f]{12}$")
    kind: ChartKind = "line"
    x: str | None = Field(None, max_length=200)
    series: list[ChartSeries] = Field(default_factory=list, max_length=12)
    x_range: tuple[float, float] | None = None
    y_range: tuple[float, float] | None = None
    log_x: bool = False
    log_y: bool = False
    filters: list[ChartFilter] = Field(default_factory=list, max_length=20)
    texts: ChartTexts = ChartTexts()
    style: ChartStyle = ChartStyle()
    stats: ChartStats = ChartStats()
    animate: ChartAnimate = ChartAnimate()
