import copy

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.datasets.events import add_event, events_of, remove_datasets
from app.datasets.models import Dataset, DatasetEvent
from app.errors import api_error
from app.jobs.models import TERMINAL, Job
from app.projects.models import Project, ProjectVersion
from app.projects.scene import Scene, remap_datasets
from app.storage.local import LocalStorage


async def project_datasets(session: AsyncSession, project_id: int) -> list[Dataset]:
    """프로젝트의 데이터(번호 순)."""
    rows = await session.scalars(select(Dataset).where(Dataset.project_id == project_id).order_by(Dataset.id))
    return list(rows)


async def dataset_counts(session: AsyncSession) -> dict[int, int]:
    """프로젝트별 데이터 개수."""
    rows = await session.execute(select(Dataset.project_id, func.count()).group_by(Dataset.project_id))
    return {pid: count for pid, count in rows.all()}


async def next_version_number(session: AsyncSession, project_id: int) -> int:
    """다음 버전 번호."""
    current = await session.scalar(
        select(func.max(ProjectVersion.number)).where(ProjectVersion.project_id == project_id)
    )
    return (current or 0) + 1


async def add_version(session: AsyncSession, project: Project, kind: str, label: str = "") -> ProjectVersion:
    """지금 장면을 버전으로 남기기."""
    version = ProjectVersion(
        project_id=project.id,
        number=await next_version_number(session, project.id),
        label=label,
        kind=kind,
        scene=copy.deepcopy(project.scene),
        scene_revision=project.scene_revision,
    )
    session.add(version)
    await session.flush()
    return version


async def missing_datasets(session: AsyncSession, project_id: int, scene: Scene) -> list[int]:
    """장면이 가리키는데 이 프로젝트에 없는 데이터 번호."""
    wanted = scene.dataset_ids()
    if not wanted:
        return []
    owned = set(await session.scalars(select(Dataset.id).where(Dataset.project_id == project_id)))
    return sorted(wanted - owned)


async def check_scene_datasets(session: AsyncSession, project_id: int, scene: Scene) -> None:
    """장면이 다른 프로젝트 · 없는 데이터를 가리키면 거부."""
    missing = await missing_datasets(session, project_id, scene)
    if missing:
        raise api_error(422, "unknown_dataset", ids=missing)


async def ensure_idle(session: AsyncSession, project_id: int) -> None:
    """처리 중인 데이터가 있으면 거부."""
    busy = await session.scalar(
        select(func.count()).select_from(Job).where(Job.project_id == project_id, Job.status.not_in(TERMINAL))
    )
    if busy:
        raise api_error(409, "project_busy", jobs=busy)


async def duplicate_project(session: AsyncSession, storage: LocalStorage, source: Project, name: str) -> Project:
    """프로젝트 복제. 원본 파일은 같은 것을 가리키고 이력은 복사한다."""
    await ensure_idle(session, source.id)
    project = Project(name=name, description=source.description, scene={}, scene_revision=0)
    session.add(project)
    await session.flush()
    mapping: dict[int, int] = {}
    for dataset in await project_datasets(session, source.id):
        twin = Dataset(
            project_id=project.id,
            filename=dataset.filename,
            format=dataset.format,
            sha256=dataset.sha256,
            size=dataset.size,
            status=dataset.status,
            is_sample=dataset.is_sample,
            meta=copy.deepcopy(dataset.meta),
            report=copy.deepcopy(dataset.report),
            display=copy.deepcopy(dataset.display),
            mapping=copy.deepcopy(dataset.mapping),
        )
        session.add(twin)
        await session.flush()
        mapping[dataset.id] = twin.id
        for event in await events_of(session, dataset.id):
            session.add(
                DatasetEvent(
                    dataset_id=twin.id, kind=event.kind, detail=copy.deepcopy(event.detail), created_at=event.created_at
                )
            )
        add_event(session, twin.id, "duplicated_from", project_id=source.id, dataset_id=dataset.id)
        storage.copy_derived(dataset.id, twin.id)
    project.scene = remap_datasets(source.scene, mapping)
    await add_version(session, project, "duplicate")
    return project


async def delete_project(session: AsyncSession, storage: LocalStorage, project: Project) -> None:
    """프로젝트와 버전 · 데이터 · 작업 기록 지우기."""
    await ensure_idle(session, project.id)
    await remove_datasets(session, storage, await project_datasets(session, project.id))
    await session.execute(delete(ProjectVersion).where(ProjectVersion.project_id == project.id))
    await session.execute(delete(Job).where(Job.project_id == project.id))
    await session.delete(project)
