import re

from fastapi import APIRouter, BackgroundTasks, Depends, File, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.datasets.pipeline import start_validation
from app.db import utcnow
from app.deps import get_runner, get_session, get_settings, get_storage
from app.errors import api_error
from app.jobs.runner import JobRunner
from app.projects import bundle
from app.projects.models import Project, ProjectVersion
from app.projects.scene import Scene, empty_scene, infer_mode
from app.projects.schemas import (
    DuplicateIn,
    ProjectIn,
    ProjectOut,
    ProjectPatch,
    ProjectSummary,
    SceneIn,
    SceneSaved,
    VersionIn,
    VersionOut,
    VersionSummary,
)
from app.projects.service import (
    add_version,
    check_scene_datasets,
    dataset_counts,
    delete_project,
    duplicate_project,
    missing_datasets,
    series_problem,
    simulation_projects,
)
from app.storage.local import LocalStorage, TooLarge

router = APIRouter(prefix="/projects", tags=["projects"])
UNSAFE_NAME = re.compile(r"[^\w.-]+")


async def _project(session: AsyncSession, project_id: int) -> Project:
    """프로젝트 찾기."""
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


async def _version(session: AsyncSession, project_id: int, version_id: int) -> ProjectVersion:
    """버전 찾기."""
    version = await session.get(ProjectVersion, version_id)
    if version is None or version.project_id != project_id:
        raise api_error(404, "version_not_found")
    return version


def _summary(project: Project, datasets: int, simulated: bool = False) -> dict:
    """목록 줄. mode 는 장면에 적힌 값, 없으면 내용으로 짐작(그래도 모르면 None → 화면이 고르게 함)."""
    return {
        "mode": infer_mode(project.scene, simulated),
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "scene_revision": project.scene_revision,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "dataset_count": datasets,
        "object_count": len((project.scene or {}).get("objects", [])),
    }


async def _out(session: AsyncSession, project: Project) -> dict:
    """장면까지 담은 응답."""
    counts = await dataset_counts(session)
    simulated = project.id in await simulation_projects(session)
    return {**_summary(project, counts.get(project.id, 0), simulated), "scene": project.scene}


def _version_out(version: ProjectVersion, with_scene: bool = False) -> dict:
    """버전 응답."""
    out = {
        "id": version.id,
        "number": version.number,
        "label": version.label,
        "kind": version.kind,
        "scene_revision": version.scene_revision,
        "created_at": version.created_at,
        "object_count": len(version.scene.get("objects", [])),
    }
    if with_scene:
        out["scene"] = version.scene
    return out


@router.get("", response_model=list[ProjectSummary])
async def list_projects(session: AsyncSession = Depends(get_session)):
    """최근에 고친 순서."""
    counts = await dataset_counts(session)
    projects = await session.scalars(select(Project).order_by(Project.updated_at.desc(), Project.id.desc()))
    simulated = await simulation_projects(session)
    return [_summary(p, counts.get(p.id, 0), p.id in simulated) for p in projects]


@router.post("", status_code=201, response_model=ProjectOut)
async def create_project(body: ProjectIn, session: AsyncSession = Depends(get_session)):
    """빈 장면으로 새 프로젝트."""
    project = Project(name=body.name, description=body.description, scene=empty_scene(body.mode), scene_revision=0)
    session.add(project)
    await session.commit()
    return await _out(session, project)


@router.post("/import", status_code=201, response_model=ProjectOut)
async def import_project(
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """내보낸 zip 으로 새 프로젝트. 원본 해시를 확인하고 다시 검증한다."""
    tmp = storage.temp_path(".zip")
    stored: list[str] = []
    try:
        with open(tmp, "wb") as out:
            size = 0
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise TooLarge()
                out.write(chunk)
        zf, payload = bundle.read_bundle(tmp)
        with zf:
            stored = bundle.store_originals(zf, payload, storage, settings.max_upload_bytes)
        project, datasets = await bundle.create_from_bundle(session, payload)
        await add_version(session, project, "import")
        await session.commit()
    except TooLarge:
        raise api_error(413, "file_too_large", max_mb=settings.max_upload_mb) from None
    except BaseException:
        await session.rollback()
        await bundle.discard_originals(session, storage, stored)
        raise
    finally:
        tmp.unlink(missing_ok=True)
    for dataset in datasets:
        await start_validation(session, runner, storage, settings, dataset)
    return await _out(session, project)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: int, session: AsyncSession = Depends(get_session)):
    """프로젝트 하나."""
    return await _out(session, await _project(session, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(project_id: int, body: ProjectPatch, session: AsyncSession = Depends(get_session)):
    """이름 · 설명 바꾸기."""
    project = await _project(session, project_id)
    if body.name is not None:
        project.name = body.name
    if body.description is not None:
        project.description = body.description
    project.updated_at = utcnow()
    await session.commit()
    return await _out(session, project)


@router.delete("/{project_id}", status_code=204)
async def remove_project(
    project_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """프로젝트 지우기(쓰는 곳 없는 원본도)."""
    project = await _project(session, project_id)
    await delete_project(session, storage, project)
    await session.commit()
    return Response(status_code=204)


@router.post("/{project_id}/duplicate", status_code=201, response_model=ProjectOut)
async def copy_project(
    project_id: int,
    body: DuplicateIn,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """프로젝트 복제."""
    source = await _project(session, project_id)
    project = await duplicate_project(session, storage, source, body.name)
    await session.commit()
    return await _out(session, project)


@router.put("/{project_id}/scene", response_model=SceneSaved)
async def save_scene(project_id: int, body: SceneIn, session: AsyncSession = Depends(get_session)):
    """장면 저장. 다른 창에서 먼저 저장했으면 409."""
    project = await _project(session, project_id)
    if body.base_revision != project.scene_revision:
        raise api_error(409, "scene_conflict", current=project.scene_revision)
    await check_scene_datasets(session, project.id, body.scene)
    project.scene = body.scene.model_dump()
    project.scene_revision += 1
    project.updated_at = utcnow()
    await session.commit()
    return {"scene_revision": project.scene_revision, "updated_at": project.updated_at}


@router.get("/{project_id}/versions", response_model=list[VersionSummary])
async def list_versions(project_id: int, session: AsyncSession = Depends(get_session)):
    """버전 기록(최근 순)."""
    await _project(session, project_id)
    rows = await session.scalars(
        select(ProjectVersion).where(ProjectVersion.project_id == project_id).order_by(ProjectVersion.number.desc())
    )
    return [_version_out(v) for v in rows]


@router.post("/{project_id}/versions", status_code=201, response_model=VersionOut)
async def save_version(project_id: int, body: VersionIn, session: AsyncSession = Depends(get_session)):
    """지금 저장된 장면을 버전으로."""
    project = await _project(session, project_id)
    version = await add_version(session, project, "manual", body.label)
    await session.commit()
    return _version_out(version, with_scene=True)


@router.get("/{project_id}/versions/{version_id}", response_model=VersionOut)
async def get_version(project_id: int, version_id: int, session: AsyncSession = Depends(get_session)):
    """버전 하나."""
    return _version_out(await _version(session, project_id, version_id), with_scene=True)


@router.post("/{project_id}/versions/{version_id}/restore", response_model=ProjectOut)
async def restore_version(project_id: int, version_id: int, session: AsyncSession = Depends(get_session)):
    """버전으로 되돌리기. 되돌리기 전 장면(backup)과 되돌린 장면(restore)을 모두 남긴다."""
    project = await _project(session, project_id)
    version = await _version(session, project_id, version_id)
    scene = Scene.model_validate(version.scene)
    missing = await missing_datasets(session, project.id, scene)
    if missing:
        raise api_error(409, "version_missing_datasets", ids=missing)
    problem = await series_problem(session, project.id, scene)
    if problem:
        raise api_error(409, "version_missing_series", **problem[1])
    await add_version(session, project, "backup", f"v{version.number}")
    project.scene = scene.model_dump()
    project.scene_revision += 1
    project.updated_at = utcnow()
    await add_version(session, project, "restore", f"v{version.number}")
    await session.commit()
    return await _out(session, project)


@router.get("/{project_id}/export")
async def export_project(
    project_id: int,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """zip 으로 내보내기(원본 파일 포함)."""
    project = await _project(session, project_id)
    path = storage.temp_path(".zip")
    await bundle.write_bundle(session, storage, project, path)
    background.add_task(path.unlink, missing_ok=True)
    safe = UNSAFE_NAME.sub("_", project.name).strip("_") or f"project_{project.id}"
    return FileResponse(path, filename=f"{safe}.svs.zip", media_type="application/zip", background=background)
