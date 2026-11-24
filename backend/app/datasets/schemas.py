from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.datasets.samples import SAMPLES
from app.jobs.schemas import JobOut

Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32, pattern=r"^[^\x00-\x1f<>]+$")]
ColumnName = Annotated[str, StringConstraints(min_length=1, max_length=300)]


class DatasetOut(BaseModel):
    """데이터 하나."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    filename: str
    format: str
    sha256: str
    size: int
    status: str
    is_sample: bool
    meta: dict | None
    report: dict | None
    display: dict | None
    mapping: dict | None
    created_at: datetime
    updated_at: datetime


class DatasetJob(BaseModel):
    """데이터와 시작한 작업."""

    dataset: DatasetOut
    job: JobOut


class EventOut(BaseModel):
    """이력 한 줄."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    detail: dict
    created_at: datetime


class UnitsPatch(BaseModel):
    """단위 지정. 값은 바꾸지 않고 기록만 한다."""

    variables: dict[str, Unit | None] = Field(default_factory=dict, max_length=500)
    length_unit: Unit | None = None


class MappingIn(BaseModel):
    """CSV 좌표 · 시간 열 고르기. time 이 없으면 시간 열 없음."""

    x: ColumnName
    y: ColumnName
    z: ColumnName | None = None
    time: ColumnName | None = None


class SampleIn(BaseModel):
    """견본 데이터 이름."""

    name: Literal[tuple(SAMPLES)]


class PreviewOut(BaseModel):
    """CSV 앞부분."""

    columns: list[str]
    rows: list[list[str]]
    truncated: bool
