"""장면에 저장하는 제출처 설정과 허용 기록. 허용 기록은 지우지 않고 쌓아 두면 나중에 어떤 확인을 받았는지 볼 수 있다."""

from typing import Literal

from pydantic import Field, model_validator

from app.publication.policies import FEATURES, LEVELS, VENUES
from app.publication.rules import approval_problem
from app.types import Strict

Feature = Literal[FEATURES]
Level = Literal[LEVELS]
MAX_APPROVALS = 200


class CustomVenue(Strict):
    """직접 정한 제출처(목록에 없는 학술지): 기능마다 규정 수준과 근거 주소."""

    name: str = Field(min_length=1, max_length=200)
    url: str | None = Field(None, max_length=500)
    disclosure: str | None = Field(None, max_length=500)
    levels: dict[Feature, Level] = Field(default_factory=dict)


class Approval(Strict):
    """기능 하나를 이 제출처 · 이 규정 판에서 쓰겠다는 확인."""

    feature: Feature
    venue: str | None = Field(None, max_length=64)
    level: Level
    policy: str = Field(min_length=1, max_length=400)
    read: bool = True
    checked_rules: bool = False
    written_permission: bool = False
    note: str | None = Field(None, max_length=1000)
    approved_at: str = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def _meets_level(self):
        """규정 수준이 요구하는 확인을 채웠는지(금지는 서면 허락 + 근거 메모)."""
        problem = approval_problem(self.model_dump(), self.level)
        if problem:
            raise ValueError(problem)
        return self


class Publication(Strict):
    """제출처(None = 미정)와 허용 기록."""

    venue: str | None = Field(None, max_length=64)
    custom: CustomVenue | None = None
    approvals: list[Approval] = Field(default_factory=list, max_length=MAX_APPROVALS)

    @model_validator(mode="after")
    def _known_venue(self):
        if self.venue is not None and self.venue != "custom" and self.venue not in VENUES:
            raise ValueError(f"unknown venue {self.venue}")
        if self.venue == "custom" and self.custom is None:
            raise ValueError("custom venue needs its settings")
        return self
