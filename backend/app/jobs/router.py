from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_session
from app.errors import api_error
from app.jobs.models import TERMINAL, Job
from app.jobs.runner import request_cancel
from app.jobs.schemas import JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])


async def _job_or_404(session: AsyncSession, job_id: int) -> Job:
    """작업 찾기."""
    job = await session.get(Job, job_id)
    if job is None:
        raise api_error(404, "job_not_found")
    return job


@router.get("", response_model=list[JobOut])
async def list_jobs(
    project_id: int | None = Query(None, ge=1),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
):
    """최근 작업 목록."""
    query = select(Job).order_by(Job.id.desc()).limit(limit)
    if project_id is not None:
        query = query.where(Job.project_id == project_id)
    return list(await session.scalars(query))


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: int, session: AsyncSession = Depends(get_session)):
    """작업 하나."""
    return await _job_or_404(session, job_id)


@router.post("/{job_id}/cancel", response_model=JobOut)
async def cancel_job(job_id: int, session: AsyncSession = Depends(get_session)):
    """취소 요청. 지금 단계가 끝난 뒤 멈춘다."""
    job = await _job_or_404(session, job_id)
    if job.status in TERMINAL:
        raise api_error(409, "job_finished", status=job.status)
    await request_cancel(session, job)
    await session.commit()
    return job
