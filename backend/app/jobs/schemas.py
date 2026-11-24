from datetime import datetime

from pydantic import BaseModel, ConfigDict


class JobOut(BaseModel):
    """작업 상태."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int | None
    dataset_id: int | None
    kind: str
    status: str
    progress: float
    step: str | None
    steps: list[str]
    cancel_requested: bool
    error: dict | None
    log: list[str]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
