"""최종 영상 API: GPU 결과 가져오기 · 상태 · mp4 묶기 · 받기 · 비우기."""

import asyncio
import shutil

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.deps import get_session, get_settings
from app.errors import api_error
from app.final import service
from app.projects.models import Project
from app.costs import service as costs
from app.costs.models import CostEntry, CostJob
from app.render.models import Render
from sqlalchemy import select

router = APIRouter(tags=["final"])
MAX_ZIP_BYTES = 20 * 1024 * 1024 * 1024


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


def _expected(project: Project, fps: int | None) -> int | None:
    anim = (project.scene or {}).get("animation") or {}
    if not fps:
        return None
    return max(1, round(anim.get("duration", 10.0) * fps))


@router.get("/projects/{project_id}/final")
async def final_status(project_id: int, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    project = await _project(session, project_id)
    base = service.folder(settings.storage_dir, project_id)
    meta = service.load_meta(base)
    return service.status(base, _expected(project, meta["fps"]))


@router.post("/projects/{project_id}/final/import")
async def final_import(project_id: int, file: UploadFile = File(...), render_id: int = Form(...),
                       session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """GPU 서버가 그린 frames zip(svs_frames.zip)을 넣는다. render_id = 그 꾸러미를 만든 렌더(클라우드 꾸러미)."""
    await _project(session, project_id)
    render = await session.get(Render, render_id)
    if render is None or render.project_id != project_id:
        raise api_error(404, "render_not_found")
    if (render.settings or {}).get("target") != "cloud_package" or render.status != "ready" or not render.report:
        raise api_error(409, "final_needs_cloud_package")
    base = service.folder(settings.storage_dir, project_id)
    tmp = base / "upload.zip"
    base.mkdir(parents=True, exist_ok=True)
    size = 0
    with tmp.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_ZIP_BYTES:
                out.close()
                tmp.unlink(missing_ok=True)
                raise api_error(413, "final_zip_too_large")
            out.write(chunk)
    try:
        done = await asyncio.to_thread(service.import_frames, base, tmp, render_id=render_id, report=render.report)
    except service.FinalError as exc:
        raise api_error(422, exc.code, **exc.params) from exc
    except (OSError, ValueError) as exc:  # 깨진 zip 등
        raise api_error(422, "final_bad_zip") from exc
    finally:
        tmp.unlink(missing_ok=True)
    report = done.pop("worker_report", None) or {}
    done["gpu_cost"] = await _record_gpu(session, render, report)
    return done


async def _record_gpu(session: AsyncSession, render: Render, report: dict) -> dict | None:
    """작업 보고서의 실제 GPU 시간 × 승인한 시간당 단가 → 비용 장부(추정, 공급자 청구로 확정 가능). 같은 보고서는 한 번만."""
    cost = (render.settings or {}).get("cost")
    seconds = float(report.get("gpu_seconds") or 0.0)
    if not cost or seconds <= 0:
        return None
    job = await session.get(CostJob, cost["job_id"])
    if job is None:
        return None
    if await session.scalar(select(CostEntry.id).where(CostEntry.job_id == job.id, CostEntry.note.like("runpod pod %"))):
        return {"job_id": job.id, "already_recorded": True}  # RunPod 자동 렌더는 pod 시간으로 이미 기록(중복 합산 막기)
    marker = f"worker report {report.get('started_at')}"
    if await session.scalar(select(CostEntry.id).where(CostEntry.job_id == job.id, CostEntry.note == marker)):
        return {"job_id": job.id, "already_recorded": True}
    amount = seconds / 3600 * float(cost["usd_per_hour"])
    await costs.record(session, job, service=cost.get("service", "cloud_gpu_instance"), amount_usd=amount, gpu_seconds=seconds, note=marker)
    return {"job_id": job.id, "gpu_seconds": seconds, "usd": round(amount, 4), "confirmed": False}


@router.post("/projects/{project_id}/final/encode")
async def final_encode(project_id: int, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    from app.render.pipeline import _ffmpeg

    project = await _project(session, project_id)
    base = service.folder(settings.storage_dir, project_id)
    expected = _expected(project, service.load_meta(base)["fps"])
    try:
        return await asyncio.to_thread(service.encode, base, _ffmpeg(), expected or 0)
    except service.FinalError as exc:
        raise api_error(422, exc.code, **exc.params) from exc


@router.get("/projects/{project_id}/final/video.mp4")
async def final_video(project_id: int, settings: Settings = Depends(get_settings)):
    video = service.folder(settings.storage_dir, project_id) / "video.mp4"
    if not video.is_file():
        raise api_error(404, "final_no_video")
    return FileResponse(video, media_type="video/mp4", filename=f"svs_project_{project_id}.mp4")


@router.delete("/projects/{project_id}/final", status_code=204)
async def final_clear(project_id: int, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    await _project(session, project_id)
    shutil.rmtree(service.folder(settings.storage_dir, project_id), ignore_errors=True)
