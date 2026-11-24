from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.analysis.params import AnalysisParams
from app.jobs.schemas import JobOut


class AnalysisIn(BaseModel):
    """계산 요청."""

    params: AnalysisParams


class DerivationOut(BaseModel):
    """계산 결과."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    dataset_id: int
    kind: str
    params: dict
    status: str
    display: dict | None
    error: dict | None
    issues: list
    created_at: datetime
    updated_at: datetime


class DerivationJob(BaseModel):
    """계산 결과와 시작한 작업(이미 있으면 job 은 None)."""

    derivation: DerivationOut
    job: JobOut | None
