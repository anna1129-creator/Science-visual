import hashlib
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.types import Component, Finite, Strict, VariableKey, Vec3

MAX_SEEDS = 2000
MAX_ISOVALUES = 20


class SeedSphere(Strict):
    """구 안에 고르게 뿌린 시작점(난수 시드 고정)."""

    kind: Literal["sphere"]
    center: Vec3
    radius: float = Field(gt=0, allow_inf_nan=False)
    count: int = Field(ge=1, le=MAX_SEEDS)


class SeedLine(Strict):
    """선분 위에 같은 간격으로 놓은 시작점."""

    kind: Literal["line"]
    start: Vec3
    end: Vec3
    count: int = Field(ge=1, le=MAX_SEEDS)


Seed = Annotated[SeedSphere | SeedLine, Field(discriminator="kind")]


class ThresholdParams(Strict):
    """값이 [lower, upper] 안인 셀만 남긴다."""

    kind: Literal["threshold"]
    variable: VariableKey
    component: Component = None
    lower: Finite
    upper: Finite

    @model_validator(mode="after")
    def _ordered(self):
        """lower ≤ upper."""
        if self.lower > self.upper:
            raise ValueError("lower must not exceed upper")
        return self


class ContourParams(Strict):
    """등값면(3D) · 등값선(2D)."""

    kind: Literal["contour"]
    variable: VariableKey
    component: Component = None
    values: list[Finite] = Field(min_length=1, max_length=MAX_ISOVALUES)

    @model_validator(mode="after")
    def _sorted_unique(self):
        """같은 값은 한 번만, 작은 순."""
        self.values = sorted(set(self.values))
        return self


class SliceParams(Strict):
    """평면으로 자른 단면을 계산한다."""

    kind: Literal["slice"]
    origin: Vec3
    normal: Vec3

    @model_validator(mode="after")
    def _normal_not_zero(self):
        """법선은 0 벡터가 아니어야 한다."""
        if sum(v * v for v in self.normal) == 0:
            raise ValueError("normal must not be zero")
        return self


class StreamlineParams(Strict):
    """벡터장을 따라 적분한 유선."""

    kind: Literal["streamlines"]
    vector: VariableKey
    seed: Seed
    direction: Literal["forward", "backward", "both"] = "both"
    integrator: Literal["rk2", "rk4", "rk45"] = "rk4"
    max_length: float | None = Field(None, gt=0, allow_inf_nan=False)


class GlyphParams(Strict):
    """벡터 화살표. 원래 점(또는 셀 중심)에서 몇 개마다 하나."""

    kind: Literal["glyphs"]
    vector: VariableKey
    max_count: int = Field(2000, ge=1, le=50_000)


class VolumeParams(Strict):
    """ImageData 볼륨 렌더링용 값."""

    kind: Literal["volume"]
    variable: VariableKey
    component: Component = None


AnalysisParams = Annotated[
    ThresholdParams | ContourParams | SliceParams | StreamlineParams | GlyphParams | VolumeParams,
    Field(discriminator="kind"),
]
KINDS = ("threshold", "contour", "slice", "streamlines", "glyphs", "volume")


def params_hash(params) -> str:
    """같은 계산인지 알아보는 해시."""
    return hashlib.sha256(params.model_dump_json().encode()).hexdigest()
