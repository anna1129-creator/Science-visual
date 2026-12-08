from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.jobs.schemas import JobOut
from app.types import Strict

MAX_PIXELS = 7680 * 4320


class RenderSettings(Strict):
    """렌더 설정. 해상도 이름(1080p · 2k · 4k)이면 width · height 는 쓰지 않는다."""

    resolution: Literal["1080p", "2k", "4k", "custom"] = "1080p"
    width: int = Field(1920, ge=16, le=7680)
    height: int = Field(1080, ge=16, le=4320)
    output: Literal["mp4", "png", "tiff"] = "mp4"
    still: bool = False
    time: float = Field(0.0, ge=0, le=3600)
    fps: int | None = Field(None, ge=1, le=120)
    duration: float | None = Field(None, gt=0, le=3600)
    samples: int = Field(64, ge=1, le=4096)
    shading: Literal["lit", "flat"] = "lit"
    shadows: Literal["none", "hard", "soft"] = "soft"
    anti_aliasing: Literal["off", "standard", "high"] = "standard"
    denoise: bool = False
    transparent: bool = False
    projection: Literal["perspective", "orthographic"] = "perspective"
    engine: Literal["cycles", "eevee"] = "cycles"
    device: Literal["auto", "cpu", "cuda", "optix"] = "auto"
    target: Literal["local", "cloud_package"] = "local"
    look: Literal["scientific", "studio", "bright", "cinematic", "doc_ink", "doc_slate", "doc_ivory", "doc_paper"] = "scientific"
    captions: bool = True
    profile: Literal["custom", "preview", "final"] = "custom"
    # ai_reference: AI 영상에 넣는 참고 그림(정지 그림 전용). 결과물이 아니라서 잡음 제거를 써도 제출처 확인 · PREVIEW 표시를 하지 않는다
    purpose: Literal["output", "ai_reference"] = "output"
    start: float = Field(0.0, ge=0, le=3600)
    cost_job_id: int | None = None  # 최종(GPU) 꾸러미: 승인된 GPU 비용 작업

    @model_validator(mode="after")
    def _check(self):
        """MP4 는 여러 프레임 · 짝수 크기(H.264 4:2:0), 투명 배경은 PNG · TIFF 만.

        engine: cycles(최종, 물리 기반 경로 추적) · eevee(미리 보기). device 는 Cycles 에만 쓴다(auto 만 CPU 로 대신함).
        target: local(이 컴퓨터에서 그림) · cloud_package(그리지 않고 GPU 서버용 꾸러미 zip 만 만듦).
        """
        if self.output == "mp4" and self.still:
            raise ValueError("mp4 needs an animation, not a still")
        if self.resolution == "custom":
            if self.width * self.height > MAX_PIXELS:
                raise ValueError("too many pixels")
            if self.output == "mp4" and (self.width % 2 or self.height % 2):
                raise ValueError("mp4 needs even width and height")
        if self.transparent and self.output == "mp4":
            raise ValueError("mp4 cannot be transparent")
        if self.profile == "final" and self.engine != "cycles":
            raise ValueError("final profile needs cycles")
        return self


class RenderIn(BaseModel):
    """렌더 요청."""

    settings: RenderSettings = RenderSettings()


class RenderOut(BaseModel):
    """렌더 한 건."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    job_id: int | None
    status: str
    settings: dict
    scene_revision: int
    report: dict | None
    outputs: list
    error: dict | None
    created_at: datetime
    finished_at: datetime | None


class RenderJob(BaseModel):
    """렌더와 그 작업."""

    render: RenderOut
    job: JobOut
