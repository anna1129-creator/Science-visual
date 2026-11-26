"""데이터 시각화 스튜디오 API: 표 올리기 · 목록 · 미리 보기 · 그래프 데이터 · 내보내기(그림 · 영상)."""

import asyncio
import shutil

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.charts import service as charts
from app.charts.schema import ChartSpec
from app.config import Settings
from app.deps import get_session, get_settings
from app.errors import api_error
from app.projects.models import Project

router = APIRouter(tags=["charts"])
MEDIA = {"png": "image/png", "svg": "image/svg+xml", "pdf": "application/pdf"}


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


def _error(exc: charts.TableError):
    status = 404 if exc.code in ("table_not_found",) else 422
    return api_error(status, exc.code, **exc.params)


@router.post("/projects/{project_id}/tables", status_code=201)
async def upload_table(project_id: int, file: UploadFile = File(...), session: AsyncSession = Depends(get_session),
                       settings: Settings = Depends(get_settings)):
    """CSV · 엑셀(xlsx) 표 올리기. 원본은 그대로 보관하고 열 정보만 만든다."""
    await _project(session, project_id)
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise api_error(413, "file_too_large", max_mb=settings.max_upload_mb)
    try:
        return await asyncio.to_thread(charts.save_table, settings.storage_dir, project_id, file.filename or "table.csv", data)
    except charts.TableError as exc:
        raise _error(exc) from exc


@router.get("/projects/{project_id}/tables")
async def tables(project_id: int, settings: Settings = Depends(get_settings)):
    return charts.list_tables(settings.storage_dir, project_id)


@router.get("/projects/{project_id}/tables/{table_id}")
async def table(project_id: int, table_id: str, settings: Settings = Depends(get_settings)):
    """열 정보 + 앞 50행(원본 그대로)."""
    try:
        meta, df = await asyncio.to_thread(charts.load, settings.storage_dir, project_id, table_id)
    except charts.TableError as exc:
        raise _error(exc) from exc
    return {**meta, "preview": charts.preview(df)}


@router.delete("/projects/{project_id}/tables/{table_id}", status_code=204)
async def delete_table(project_id: int, table_id: str, settings: Settings = Depends(get_settings)):
    folder = charts.tables_dir(settings.storage_dir, project_id) / table_id
    if not (folder / "meta.json").is_file():
        raise api_error(404, "table_not_found", table=table_id)
    shutil.rmtree(folder, ignore_errors=True)
    return Response(status_code=204)


async def _data(settings: Settings, project_id: int, spec: ChartSpec) -> dict:
    try:
        meta, df = await asyncio.to_thread(charts.load, settings.storage_dir, project_id, spec.table_id)
        return await asyncio.to_thread(charts.chart_data, meta, df, spec)
    except charts.TableError as exc:
        raise _error(exc) from exc


@router.post("/projects/{project_id}/charts/data")
async def chart_data(project_id: int, spec: ChartSpec, settings: Settings = Depends(get_settings)):
    """그래프 데이터(거른 사본) · 변환 기록 · 통계. 원본은 바뀌지 않는다."""
    return await _data(settings, project_id, spec)


@router.post("/projects/{project_id}/charts/export")
async def chart_export(project_id: int, spec: ChartSpec, format: str = Query("png", pattern="^(png|svg|pdf)$"),
                       settings: Settings = Depends(get_settings)):
    data = await _data(settings, project_id, spec)
    body = await asyncio.to_thread(charts.export, spec, data, format)
    return Response(body, media_type=MEDIA[format], headers={"Content-Disposition": f'attachment; filename="chart_{spec.id}.{format}"'})


@router.post("/projects/{project_id}/charts/video")
async def chart_video(project_id: int, spec: ChartSpec, settings: Settings = Depends(get_settings)):
    """그래프가 x 순서대로 그려지는 mp4(내 컴퓨터, 무료)."""
    data = await _data(settings, project_id, spec)
    body = await asyncio.to_thread(charts.animate, spec, data)
    return Response(body, media_type="video/mp4", headers={"Content-Disposition": f'attachment; filename="chart_{spec.id}.mp4"'})
