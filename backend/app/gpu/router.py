"""RunPod 자동 렌더 API: 상태 · GPU 목록(공식 가격) · 견적(GPU 비용 작업) · 시작 · 진행 · 취소."""

import asyncio
import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import service as cs
from app.costs.models import CostJob
from app.deps import get_session
from app.errors import api_error
from app.gpu import orchestrator, runpod
from app.gpu.models import GpuRun
from app.render.models import Render

router = APIRouter(tags=["gpu"])
STARTUP_MINUTES = 12.0  # pod 시작 + Blender 받기(예상)


def _api(request: Request):
    injected = getattr(request.app.state, "runpod_api", None)
    if injected is not None:
        return injected
    api_key = runpod.key()
    if not api_key:
        raise api_error(400, "runpod_key_missing")
    return runpod.RunPodApi(api_key)


class EstimateIn(BaseModel):
    gpu_id: str = Field(min_length=1, max_length=80)
    cloud: Literal["secure", "community"] = "secure"
    frames: int = Field(ge=1, le=100_000)
    seconds_per_frame: float = Field(gt=0, le=36_000)
    settings_key: str = Field(min_length=1, max_length=200)


class RunIn(BaseModel):
    render_id: int


@router.get("/gpu/runpod/status")
async def status():
    return {"key_configured": bool(runpod.key()), "image": runpod.pod_image(), "price_source": runpod.PRICE_SOURCE}


@router.get("/gpu/runpod/gpus")
async def gpus(request: Request):
    try:
        found = await _api(request).gpus()
    except runpod.RunPodError as exc:
        raise api_error(502, "runpod_failed", message=str(exc)[:300]) from exc
    out = []
    for g in found:
        price = g.get("price") or {}
        out.append({"id": g.get("id"), "name": g.get("name"), "memory": g.get("memory"), "secure": price.get("secure"), "community": price.get("community")})
    return sorted(out, key=lambda g: (g["secure"] or 1e9))


@router.post("/projects/{project_id}/gpu/runpod/estimate")
async def estimate(project_id: int, body: EstimateIn, request: Request, session: AsyncSession = Depends(get_session)):
    """RunPod 공식 목록 가격으로 GPU 비용 작업(kind gpu_render)을 만든다. 승인되면 최종 꾸러미를 만들고 자동 렌더할 수 있다."""
    try:
        catalog = {g.get("id"): g for g in await _api(request).gpus()}
    except runpod.RunPodError as exc:
        raise api_error(502, "runpod_failed", message=str(exc)[:300]) from exc
    gpu = catalog.get(body.gpu_id)
    price = ((gpu or {}).get("price") or {}).get(body.cloud)
    if price is None:
        raise api_error(409, "cost_price_unknown", service="gpu", name=f"runpod/{body.gpu_id}/{body.cloud}")
    hours = body.frames * body.seconds_per_frame / 3600
    item = {"service": "cloud_gpu_instance", "gpu_type": body.gpu_id, "hours": hours, "startup_minutes": STARTUP_MINUTES,
            "catalog_usd_per_hour": float(price), "catalog_source": f"{runpod.PRICE_SOURCE}, {body.cloud}"}
    extra = {"provider": "runpod", "gpu_id": body.gpu_id, "cloud": body.cloud}
    key = "runpod:" + hashlib.sha256(json.dumps([project_id, body.model_dump()], sort_keys=True).encode()).hexdigest()[:40]
    try:
        job, checks = await cs.estimate(session, project_id=project_id, kind="gpu_render",
                                        title=f"RunPod {body.gpu_id} · {body.frames} frames", items=[item], idempotency_key=key, extra=extra,
                                        minutes=hours * 60 + STARTUP_MINUTES)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    return await cs.job_out(session, job, checks)


@router.post("/projects/{project_id}/gpu/runpod/run", status_code=202)
async def start_run(project_id: int, body: RunIn, request: Request, session: AsyncSession = Depends(get_session)):
    """승인된 RunPod GPU 비용 작업으로 만든 최종 꾸러미를 RunPod 에서 그린다(한 번에 하나)."""
    render = await session.get(Render, body.render_id)
    if render is None or render.project_id != project_id or render.status != "ready" or (render.settings or {}).get("target") != "cloud_package":
        raise api_error(409, "final_needs_cloud_package")
    cost = (render.settings or {}).get("cost") or {}
    job = await session.get(CostJob, cost.get("job_id")) if cost.get("job_id") else None
    if job is None or (job.spec.get("extra") or {}).get("provider") != "runpod" or job.job_status != "running":
        raise api_error(402, "cost_not_approved")
    busy = await session.scalar(select(GpuRun.id).where(GpuRun.state.in_(("queued", "starting", "uploading", "rendering", "importing"))))
    if busy:
        raise api_error(409, "runpod_busy", run_id=busy)
    if await session.scalar(select(GpuRun.id).where(GpuRun.cost_job_id == job.id)):
        raise api_error(409, "cost_job_already_used", status=job.job_status)  # 같은 승인으로 두 번 돌리지 않음
    api = _api(request)
    extra = job.spec["extra"]
    run = GpuRun(project_id=project_id, render_id=render.id, cost_job_id=job.id, gpu_id=extra["gpu_id"], cloud=extra["cloud"])
    session.add(run)
    await session.commit()
    factory = getattr(request.app.state, "pod_server_factory", None) or runpod.PodServer
    task = asyncio.create_task(orchestrator.run_pod(request.app, run.id, api, factory))
    tasks = getattr(request.app.state, "gpu_tasks", None)
    if tasks is None:
        tasks = request.app.state.gpu_tasks = set()
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return orchestrator.run_out(run)


@router.get("/gpu/runs")
async def list_runs(project_id: int | None = Query(None), session: AsyncSession = Depends(get_session)):
    q = select(GpuRun).order_by(GpuRun.id.desc()).limit(50)
    if project_id is not None:
        q = q.where(GpuRun.project_id == project_id)
    return [orchestrator.run_out(r) for r in await session.scalars(q)]


@router.get("/gpu/runs/{run_id}")
async def get_run(run_id: int, session: AsyncSession = Depends(get_session)):
    run = await session.get(GpuRun, run_id)
    if run is None:
        raise api_error(404, "runpod_run_not_found")
    return orchestrator.run_out(run)


@router.post("/gpu/runs/{run_id}/cancel")
async def cancel_run(run_id: int, session: AsyncSession = Depends(get_session)):
    """취소: 다음 확인 때 pod 를 지우고(확인까지) 멈춘다. 이미 쓴 GPU 시간은 비용에 남는다."""
    run = await session.get(GpuRun, run_id)
    if run is None:
        raise api_error(404, "runpod_run_not_found")
    run.cancel_requested = True
    await session.commit()
    return orchestrator.run_out(run)
