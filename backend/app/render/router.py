import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.models import Derivation
from app.analysis.params import params_hash
from app.config import Settings
from app.costs import service as costs
from app.datasets.models import Dataset
from app.deps import get_runner, get_session, get_settings, get_storage
from app.errors import api_error
from app.jobs.runner import JobRunner
from app.projects.models import Project
from app.projects.scene import Scene
from app.publication import rules as publication_rules
from app.render import blender_lib, pipeline
from app.render.models import Render
from app.render.package import resolution
from app.render.schemas import RenderIn, RenderJob, RenderOut
from app.series.models import Series
from app.series.service import common_stats
from app.storage.local import LocalStorage

router = APIRouter(tags=["renders"])


async def build_plan(session: AsyncSession, storage: LocalStorage, project: Project) -> dict:
    """저장된 장면과 그 장면이 쓰는 표시 파일 · 계산 결과 위치(렌더 스레드는 DB 를 만지지 않는다)."""
    scene = Scene.model_validate(project.scene)
    rows = list(await session.scalars(select(Dataset).where(Dataset.project_id == project.id)))
    by_id = {d.id: d for d in rows}
    datasets = {
        d.id: {"display": d.display, "meta": d.meta, "path": str(storage.display_path(d.id))}
        for d in rows
        if d.status == "ready" and d.display
    }
    series = {}
    for binding in scene.series_bindings():
        s = await session.get(Series, binding.series_id)
        if s is None:
            continue
        members = [by_id[i] for i in s.dataset_ids if i in by_id]
        series[s.id] = {"dataset_ids": list(s.dataset_ids), "stats": common_stats(members)}
    derivations = {}
    for obj in scene.objects:
        if obj.analysis is None:
            continue
        dataset = by_id.get(obj.analysis.dataset_id)
        if dataset is None:
            continue
        found = await session.scalar(
            select(Derivation).where(
                Derivation.dataset_id == dataset.id,
                Derivation.params_hash == params_hash(obj.analysis.params),
                Derivation.source_sha256 == dataset.sha256,
                Derivation.status == "ready",
            )
        )
        if found is not None and found.display:
            derivations[obj.id] = {"display": found.display, "meta": dataset.meta, "path": str(storage.analysis_path(dataset.id, found.id))}
    return {"scene": scene.model_dump(), "datasets": datasets, "series": series, "derivations": derivations}


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


async def _render(session: AsyncSession, render_id: int) -> Render:
    render = await session.get(Render, render_id)
    if render is None:
        raise api_error(404, "render_not_found")
    return render


@router.post("/projects/{project_id}/renders", status_code=202, response_model=RenderJob)
async def start_render(
    project_id: int,
    body: RenderIn,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """저장된 장면을 Blender 로 렌더(서버 최종 렌더). 화면 미리 보기와 따로다.

    target=cloud_package 이면 그리지 않고 GPU 서버용 꾸러미만 만든다(이 컴퓨터에 Blender 가 없어도 됨).
    """
    options = body.settings.model_dump()
    if options["target"] == "local" and not settings.blender_path:
        raise api_error(503, "render_unavailable")
    project = await _project(session, project_id)
    anim = (project.scene or {}).get("animation") or {}
    fps = options["fps"] or anim.get("fps", 30)
    frames = 1 if options["still"] else max(1, round((options["duration"] or anim.get("duration", 10.0)) * fps))
    if frames > settings.max_render_frames:
        raise api_error(422, "render_too_many_frames", frames=frames, limit=settings.max_render_frames)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    # 미리 보기 프로필의 잡음 제거는 확인용(화면에 PREVIEW 표시, 제출용 아님)이라 제출처 확인을 묻지 않는다
    if options.get("purpose") == "ai_reference" and not options["still"]:
        raise api_error(422, "render_reference_still_only")
    used = (["ai_processing"] if options["denoise"] and options["engine"] == "cycles" and options["profile"] != "preview"
            and options.get("purpose") != "ai_reference" else [])
    for feature in used:
        try:
            publication_rules.require(publication, feature)
        except publication_rules.NotConfirmed as exc:
            raise api_error(409, "publication_not_confirmed", feature=feature, level=exc.state["level"], state=exc.state["state"])
    cost = None
    if options["target"] == "cloud_package" and options["profile"] == "final":
        try:
            job = await costs.require_approved(session, options.get("cost_job_id"), project_id=project.id, kind="gpu_render")
        except costs.CostError as exc:
            raise api_error(exc.http, exc.code, **exc.params) from exc
        item = next(i for i in job.spec["items"] if i["service"] in costs.GPU_SERVICES)
        cost = {"job_id": job.id, "gpu_type": item["gpu_type"], "usd_per_hour": item["usd_per_hour"], "service": item["service"],
                "approved_total": job.approved_total_cost}
    options["cost"] = cost
    plan = await build_plan(session, storage, project)
    render = Render(project_id=project.id, settings=options, scene_revision=project.scene_revision, outputs=[])
    session.add(render)
    await session.flush()
    steps = pipeline.steps_for(options)
    job = await runner.create(session, "render", steps, project_id=project.id)
    render.job_id = job.id
    await session.commit()
    width, height = resolution(options)
    state = {
        "render_id": render.id,
        "plan": plan,
        "settings": options,
        "dir": storage.render_dir(render.id),
        "blender": settings.blender_path,
        "triangle_limit": settings.max_render_triangles,
        "size": (width, height),
        "publication": {
            "venue": publication["venue"],
            "policy": publication_rules.feature_state(publication, "ai_processing")["policy"],
            "ai_features_used": used,
            "disclosures": publication_rules.disclosures(publication, used),
        },
    }
    runner.start(job.id, steps, state, pipeline.hooks_for(runner.db, render.id))
    return {"render": render, "job": job}


@router.get("/renders", response_model=list[RenderOut])
async def list_renders(project_id: int | None = Query(None), session: AsyncSession = Depends(get_session)):
    """렌더 목록(최근 것부터). project_id 로 거를 수 있다."""
    query = select(Render).order_by(Render.id.desc())
    if project_id is not None:
        query = query.where(Render.project_id == project_id)
    return list(await session.scalars(query))


@router.get("/renders/{render_id}", response_model=RenderOut)
async def get_render(render_id: int, session: AsyncSession = Depends(get_session)):
    """렌더 하나."""
    return await _render(session, render_id)


@router.get("/renders/{render_id}/files/{name}")
async def render_file(
    render_id: int, name: str, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """결과 파일 내려받기. 목록에 있는 이름만(경로 이동 막기)."""
    render = await _render(session, render_id)
    allowed = {o["filename"] for o in render.outputs or []}
    if name not in allowed:
        raise api_error(404, "render_file_not_found")
    path = storage.render_dir(render.id) / name
    if not path.is_file():
        raise api_error(410, "render_file_missing")
    return FileResponse(path, filename=f"render_{render.id}_{name}")


@router.delete("/renders/{render_id}", status_code=204)
async def delete_render(render_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)):
    """렌더 지우기(진행 중이면 먼저 취소)."""
    render = await _render(session, render_id)
    if render.status == "processing":
        raise api_error(409, "render_running")
    await session.delete(render)
    await session.commit()
    await asyncio.to_thread(storage.delete_render, render_id)


_versions: dict[str | None, dict] = {}


async def find_gpus(settings: Settings) -> dict:
    """Blender 를 잠깐 켜서 Cycles 가 보는 GPU 를 찾는다(렌더 안 함). 자동 장치가 무엇을 쓸지도."""
    if not settings.blender_path:
        return {"blender": False, "available": {}, "auto": None, "names": []}
    probe = Path(pipeline.__file__).resolve().parent / "gpu_probe.py"
    cmd = [settings.blender_path, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "-P", str(probe)]
    try:
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=180)
    except (OSError, asyncio.TimeoutError):
        return {"blender": True, "available": {}, "auto": None, "names": [], "error": "probe_failed"}
    for line in out.decode("utf-8", "replace").splitlines():
        found = blender_lib.parse_gpus_line(line.strip())
        if found is not None:
            return {"blender": True, **found}
    return {"blender": True, "available": {}, "auto": None, "names": [], "error": "probe_failed"}


@router.get("/render/gpus")
async def gpus(settings: Settings = Depends(get_settings)):
    """이 컴퓨터에서 렌더에 쓸 수 있는 GPU(연결하면 자동 장치가 바로 씀)."""
    return await find_gpus(settings)


async def tool_versions(settings: Settings) -> dict:
    """Blender · ffmpeg 버전(경로마다 처음 한 번만 실행해서 기억)."""
    key = settings.blender_path
    if key not in _versions:
        blender = await asyncio.to_thread(pipeline.blender_version, key)
        ffmpeg = await asyncio.to_thread(pipeline.ffmpeg_version)
        _versions[key] = {"blender": blender, "ffmpeg": ffmpeg, "available": bool(key and blender and ffmpeg)}
    return _versions[key]
