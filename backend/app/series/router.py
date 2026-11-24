from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_session
from app.errors import api_error
from app.projects.models import Project
from app.projects.scene import Scene
from app.series.models import Series
from app.series.schemas import SeriesIn, SeriesOut
from app.series.service import check_members, common_stats, members, order_members, series_of_project

router = APIRouter(tags=["series"])


async def _project(session: AsyncSession, project_id: int) -> Project:
    """프로젝트 찾기."""
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


async def series_out(session: AsyncSession, series: Series) -> dict:
    """응답. 범위는 읽을 때마다 지금 메타데이터로 계산한다."""
    return {
        "id": series.id,
        "project_id": series.project_id,
        "name": series.name,
        "dataset_ids": series.dataset_ids,
        "times": series.times,
        "time_source": series.time_source,
        "stats": common_stats(await members(session, series)),
        "created_at": series.created_at,
    }


@router.get("/projects/{project_id}/series", response_model=list[SeriesOut])
async def list_series(project_id: int, session: AsyncSession = Depends(get_session)):
    """프로젝트의 시계열."""
    await _project(session, project_id)
    return [await series_out(session, s) for s in await series_of_project(session, project_id)]


@router.post("/projects/{project_id}/series", status_code=201, response_model=SeriesOut)
async def create_series(project_id: int, body: SeriesIn, session: AsyncSession = Depends(get_session)):
    """여러 VTK 파일을 시계열로. TimeValue 가 모두 있으면 그 순서, 없으면 고른 순서."""
    await _project(session, project_id)
    datasets = await check_members(session, project_id, body.dataset_ids)
    ordered, times, source = order_members(datasets)
    series = Series(
        project_id=project_id, name=body.name, dataset_ids=[d.id for d in ordered], times=times, time_source=source
    )
    session.add(series)
    await session.commit()
    return await series_out(session, series)


@router.delete("/series/{series_id}", status_code=204)
async def delete_series(series_id: int, session: AsyncSession = Depends(get_session)):
    """장면에서 쓰지 않는 시계열만 지운다(데이터셋은 남는다)."""
    series = await session.get(Series, series_id)
    if series is None:
        raise api_error(404, "series_not_found")
    project = await _project(session, series.project_id)
    users = [o.name for o in Scene.model_validate(project.scene).objects if o.data and o.data.series_id == series_id]
    if users:
        raise api_error(409, "series_in_use", objects=users)
    await session.delete(series)
    await session.commit()
    return Response(status_code=204)
