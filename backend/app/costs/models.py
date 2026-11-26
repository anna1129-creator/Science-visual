"""비용 기록(개인 사용). 모든 금액은 USD.

- CostJob: 유료 작업 하나 = 예상 · 승인 · 실제 비용 기록(지시서의 Job Cost Record).
- CostEntry: 실제로 생긴 비용 한 줄(장부). 누적 합계는 장부만 더한다 → 작업 기록과 장부를 둘 다 더해 중복되는 일이 없다.
- CostApproval: 승인 · 거절 기록(언제 · 어떤 작업 · 어떤 사양 해시 · 한도 초과 여부).
- CostSetting: 한도 · 단가 설정(한 줄).
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime, utcnow


class CostSetting(Base):
    __tablename__ = "cost_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CostJob(Base):
    __tablename__ = "cost_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int | None] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(40))            # paper_read · gpu_render · ...
    title: Mapped[str] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True)
    spec: Mapped[dict] = mapped_column(JSON)                  # 항목 · 단가 · 토큰 · GPU 시간(승인 대상 그대로)
    spec_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    job_status: Mapped[str] = mapped_column(String(16), default="estimated")  # estimated · approved · running · completed · failed · cancelled · rejected
    approval_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending · approved · rejected · superseded
    approval_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # normal · over_budget
    approved_by_user: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    over_budget_amount: Mapped[float] = mapped_column(Float, default=0.0)
    over_budget_reasons: Mapped[list] = mapped_column(JSON, default=list)
    estimated: Mapped[dict] = mapped_column(JSON, default=dict)   # 서비스별 예상(USD)
    estimated_total_cost: Mapped[float] = mapped_column(Float, default=0.0)
    approved_total_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    gpu_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    api_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    estimated_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    gpu_stopped_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # GPU 서버를 끈 것을 사용자가 확인한 시각
    gpu_stop_note: Mapped[str | None] = mapped_column(String(300), nullable=True)


class CostEntry(Base):
    __tablename__ = "cost_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int | None] = mapped_column(Integer, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, index=True)
    service: Mapped[str] = mapped_column(String(40))          # SERVICES 중 하나
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    amount_usd: Mapped[float] = mapped_column(Float)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)  # 공급자 청구로 확정 / 아직 추정
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    gpu_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    attempt: Mapped[int] = mapped_column(Integer, default=1)  # 재시도 · 재생성 번호
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CostApproval(Base):
    __tablename__ = "cost_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(Integer, index=True)
    decision: Mapped[str] = mapped_column(String(16))         # approved · rejected
    approval_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    spec_hash: Mapped[str] = mapped_column(String(64))
    estimated_total_cost: Mapped[float] = mapped_column(Float)
    over_budget_amount: Mapped[float] = mapped_column(Float, default=0.0)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    spent_month_at_decision: Mapped[float] = mapped_column(Float, default=0.0)
    spent_total_at_decision: Mapped[float] = mapped_column(Float, default=0.0)
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
