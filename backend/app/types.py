import math
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _finite(values: list[float]) -> list[float]:
    """NaN · 무한대 막기."""
    if not all(math.isfinite(v) for v in values):
        raise ValueError("values must be finite")
    return values


def _positive(values: list[float]) -> list[float]:
    """0 보다 큰 값만."""
    if not all(v > 0 for v in values):
        raise ValueError("values must be positive")
    return values


Vec3 = Annotated[list[float], Field(min_length=3, max_length=3), AfterValidator(_finite)]
Size3 = Annotated[Vec3, AfterValidator(_positive)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
VariableKey = Annotated[str, Field(pattern=r"^(point|cell):.+$", max_length=300)]
Component = Annotated[int, Field(ge=0, le=8)] | Literal["magnitude"] | None


class Strict(BaseModel):
    """모르는 칸은 거부."""

    model_config = ConfigDict(extra="forbid")
