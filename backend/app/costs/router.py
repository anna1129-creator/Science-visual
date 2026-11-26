"""비용 API(개인 사용): 설정 · 요약(대시보드) · 작업 예상 · 승인 · 거절 · 실제 비용 기록 · 확정 · 끝 · 승인 기록."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import service as cs
from app.costs.models import CostApproval, CostEntry
from app.deps import get_session
from app.errors import api_error

router = APIRouter(prefix="/costs", tags=["costs"])


def _err(exc: cs.CostError):
    return api_error(exc.http, exc.code, **exc.params)


class Item(BaseModel):
    service: str
    provider: str | None = None
    model: str | None = None
    input_tokens: int = Field(0, ge=0)
    output_tokens: int = Field(0, ge=0)
    output_is_upper_bound: bool = False
    gpu_type: str | None = None
    hours: float = Field(0.0, ge=0, le=1000)
    startup_minutes: float = Field(5.0, ge=0, le=600)
    amount_usd: float | None = Field(None, ge=0)
    name: str | None = None
    source: str | None = None


class EstimateIn(BaseModel):
    project_id: int | None = None
    kind: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=200)
    items: list[Item] = Field(min_length=1, max_length=50)
    idempotency_key: str = Field(min_length=4, max_length=120)
    minutes: float | None = Field(None, ge=0)
    extra: dict = Field(default_factory=dict)


class ApproveIn(BaseModel):
    spec_hash: str
    over_budget_ack: bool = False


class ActualIn(BaseModel):
    service: str
    amount_usd: float = Field(ge=0)
    provider: str | None = None
    model: str | None = None
    input_tokens: int = Field(0, ge=0)
    output_tokens: int = Field(0, ge=0)
    gpu_seconds: float = Field(0.0, ge=0)
    confirmed: bool = False
    attempt: int = Field(1, ge=1)
    note: str = Field("", max_length=300)


class ConfirmIn(BaseModel):
    amount_usd: float = Field(ge=0)
    note: str = Field("", max_length=300)


class FinishIn(BaseModel):
    status: Literal["completed", "failed", "cancelled"]


@router.get("/settings")
async def read_settings(session: AsyncSession = Depends(get_session)):
    return {"settings": await cs.get_settings(session), "fixed": cs.FIXED_RULES, "builtin_llm_prices": cs.BUILTIN_LLM_PRICES,
            "builtin_source": cs.BUILTIN_SOURCE, "services": cs.SERVICES}


@router.put("/settings")
async def write_settings(patch: dict, session: AsyncSession = Depends(get_session)):
    try:
        return {"settings": await cs.put_settings(session, patch)}
    except cs.CostError as exc:
        raise _err(exc) from exc
    except Exception as exc:  # noqa: BLE001 — 잘못된 시간대 등
        raise api_error(422, "cost_setting_invalid", message=str(exc)[:200]) from exc


@router.get("/summary")
async def read_summary(session: AsyncSession = Depends(get_session)):
    return await cs.summary(session)


@router.get("/snapshot")
async def read_snapshot(session: AsyncSession = Depends(get_session)):
    return await cs.snapshot(session)


@router.post("/jobs", status_code=201)
async def create_job(body: EstimateIn, session: AsyncSession = Depends(get_session)):
    try:
        job, state = await cs.estimate(session, project_id=body.project_id, kind=body.kind, title=body.title,
                                       items=[i.model_dump(exclude_none=True) for i in body.items], idempotency_key=body.idempotency_key,
                                       extra=body.extra, minutes=body.minutes)
    except cs.CostError as exc:
        raise _err(exc) from exc
    return await cs.job_out(session, job, state)


@router.get("/jobs/{job_id}")
async def read_job(job_id: int, session: AsyncSession = Depends(get_session)):
    try:
        job = await cs._job(session, job_id)
    except cs.CostError as exc:
        raise _err(exc) from exc
    state = await cs.checks(session, await cs.get_settings(session), job.estimated, job.estimated_total_cost, job.id) if job.job_status == "estimated" else None
    return await cs.job_out(session, job, state)


@router.post("/jobs/{job_id}/approve")
async def approve_job(job_id: int, body: ApproveIn, session: AsyncSession = Depends(get_session)):
    try:
        job, state = await cs.approve(session, job_id, body.spec_hash, body.over_budget_ack)
    except cs.CostError as exc:
        raise _err(exc) from exc
    return await cs.job_out(session, job, state)


@router.post("/jobs/{job_id}/reject")
async def reject_job(job_id: int, session: AsyncSession = Depends(get_session)):
    try:
        return await cs.job_out(session, await cs.reject(session, job_id))
    except cs.CostError as exc:
        raise _err(exc) from exc


@router.post("/jobs/{job_id}/actual", status_code=201)
async def add_actual(job_id: int, body: ActualIn, session: AsyncSession = Depends(get_session)):
    """밖에서 쓴 비용 기록(예: GPU 서버 시간 · 공급자 청구). 이미 쓴 돈이라 실패 · 취소 작업에도 기록할 수 있다."""
    try:
        job = await cs._job(session, job_id)
        if job.approval_status != "approved":
            raise cs.CostError("cost_not_approved", 402)
        await cs.record(session, job, **body.model_dump())
    except cs.CostError as exc:
        raise _err(exc) from exc
    return await cs.job_out(session, job)


@router.put("/entries/{entry_id}")
async def confirm_entry(entry_id: int, body: ConfirmIn, session: AsyncSession = Depends(get_session)):
    """추정으로 적은 비용을 공급자 청구 금액으로 확정(새 줄을 더하지 않고 그 줄을 바꿔 중복 합산을 막음)."""
    entry = await session.get(CostEntry, entry_id)
    if entry is None:
        raise api_error(404, "cost_entry_not_found")
    entry.amount_usd = body.amount_usd
    entry.confirmed = True
    entry.note = (body.note or entry.note)[:300]
    await session.commit()
    return {"id": entry.id, "amount_usd": entry.amount_usd, "confirmed": True}


@router.get("/jobs/{job_id}/entries")
async def job_entries(job_id: int, session: AsyncSession = Depends(get_session)):
    rows = await session.scalars(select(CostEntry).where(CostEntry.job_id == job_id).order_by(CostEntry.id))
    return [{"id": e.id, "service": e.service, "provider": e.provider, "model": e.model, "amount_usd": e.amount_usd, "confirmed": e.confirmed,
             "input_tokens": e.input_tokens, "output_tokens": e.output_tokens, "gpu_seconds": e.gpu_seconds, "attempt": e.attempt,
             "note": e.note, "created_at": e.created_at} for e in rows]


@router.post("/jobs/{job_id}/finish")
async def finish_job(job_id: int, body: FinishIn, session: AsyncSession = Depends(get_session)):
    try:
        job = await cs._job(session, job_id)
        return await cs.job_out(session, await cs.finish(session, job, body.status))
    except cs.CostError as exc:
        raise _err(exc) from exc


class StopIn(BaseModel):
    note: str = Field("", max_length=300)


@router.post("/jobs/{job_id}/gpu-stopped")
async def gpu_stopped(job_id: int, body: StopIn, session: AsyncSession = Depends(get_session)):
    """GPU 서버가 꺼진 것을 확인했다고 기록(공급자 API 가 연결되기 전까지는 사용자 확인)."""
    from datetime import datetime, timezone

    try:
        job = await cs._job(session, job_id)
    except cs.CostError as exc:
        raise _err(exc) from exc
    job.gpu_stopped_at = datetime.now(timezone.utc)
    job.gpu_stop_note = body.note or "confirmed by user"
    await session.commit()
    return await cs.job_out(session, job)


@router.get("/approvals")
async def approvals(session: AsyncSession = Depends(get_session)):
    rows = await session.scalars(select(CostApproval).order_by(CostApproval.id.desc()).limit(100))
    return [{"id": a.id, "job_id": a.job_id, "decision": a.decision, "approval_type": a.approval_type, "estimated_total_cost": a.estimated_total_cost,
             "over_budget_amount": a.over_budget_amount, "reasons": a.reasons, "spent_month_at_decision": a.spent_month_at_decision,
             "spent_total_at_decision": a.spent_total_at_decision, "decided_at": a.decided_at} for a in rows]
