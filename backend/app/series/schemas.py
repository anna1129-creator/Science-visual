from datetime import datetime

from pydantic import BaseModel, Field

from app.projects.schemas import Name


class SeriesIn(BaseModel):
    """시계열 만들기."""

    name: Name
    dataset_ids: list[int] = Field(min_length=2, max_length=1000)


class SeriesOut(BaseModel):
    """시계열. stats 는 모든 시각을 통틀어 계산한 변수 범위."""

    id: int
    project_id: int
    name: str
    dataset_ids: list[int]
    times: list[float | None]
    time_source: str
    stats: dict
    created_at: datetime
