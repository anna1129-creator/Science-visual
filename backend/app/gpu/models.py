"""RunPod 자동 렌더 한 번의 기록(상태 · pod · 비용 · 지움 확인)."""

from datetime import datetime

from sqlalchemy import Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime, utcnow


class GpuRun(Base):
    __tablename__ = "gpu_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    render_id: Mapped[int] = mapped_column(Integer)
    cost_job_id: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(20), default="runpod")
    gpu_id: Mapped[str] = mapped_column(String(80))
    cloud: Mapped[str] = mapped_column(String(12))
    pod_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    state: Mapped[str] = mapped_column(String(20), default="queued")  # queued · starting · uploading · rendering · importing · done · failed · cancelled
    message: Mapped[str] = mapped_column(String(400), default="")
    frames_done: Mapped[int] = mapped_column(Integer, default=0)
    frames_total: Mapped[int] = mapped_column(Integer, default=0)
    cost_per_hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    uptime_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    terminated_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
