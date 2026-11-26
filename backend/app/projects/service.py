import copy

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.datasets.events import add_event, events_of, remove_datasets
from app.datasets.models import Dataset, DatasetEvent
from app.errors import api_error
from app.jobs.models import TERMINAL, Job
from app.projects.models import Project, ProjectVersion
from app.projects.scene import Scene, remap_datasets
from app.series.models import Series
from app.series.service import series_of_project
from app.storage.local import LocalStorage


async def project_datasets(session: AsyncSession, project_id: int) -> list[Dataset]:
    """프로젝트의 데이터(번호 순)."""
    rows = await session.scalars(select(Dataset).where(Dataset.project_id == project_id).order_by(Dataset.id))
    return list(rows)


async def dataset_counts(session: AsyncSession) -> dict[int, int]:
    """프로젝트별 데이터 개수."""
    rows = await session.execute(select(Dataset.project_id, func.count()).group_by(Dataset.project_id))
    return {pid: count for pid, count in rows.all()}


async def simulation_projects(session: AsyncSession) -> set[int]:
    """계산(시뮬레이션) 기록이 있는 프로젝트 번호 — 예전 프로젝트의 모드 짐작에 씀."""
    from app.simulations.models import Simulation

    rows = await session.execute(select(Simulation.project_id).distinct())
    return {pid for (pid,) in rows.all()}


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


async def series_problem(session: AsyncSession, project_id: int, scene: Scene) -> tuple[str, dict] | None:
    """시계열 연결이 틀린 첫 곳 (오류 코드, 값). 없으면 None."""
    for binding in scene.series_bindings():
        series = await session.get(Series, binding.series_id)
        if series is None or series.project_id != project_id:
            return "unknown_series", {"id": binding.series_id}
        steps = series.dataset_ids
        if binding.time_index >= len(steps) or steps[binding.time_index] != binding.dataset_id:
            return "series_step_mismatch", {"id": series.id, "time_index": binding.time_index}
    return None


async def check_scene_datasets(session: AsyncSession, project_id: int, scene: Scene) -> None:
    """장면이 다른 프로젝트 · 없는 데이터 · 틀린 시계열 단계를 가리키면 거부."""
    missing = await missing_datasets(session, project_id, scene)
    if missing:
        raise api_error(422, "unknown_dataset", ids=missing)
    problem = await series_problem(session, project_id, scene)
    if problem:
        raise api_error(422, problem[0], **problem[1])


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
    series_map: dict[int, int] = {}
    for series in await series_of_project(session, source.id):
        copy_series = Series(
            project_id=project.id,
            name=series.name,
            dataset_ids=[mapping[i] for i in series.dataset_ids],
            times=list(series.times),
            time_source=series.time_source,
        )
        session.add(copy_series)
        await session.flush()
        series_map[series.id] = copy_series.id
    project.scene = remap_datasets(source.scene, mapping, series_map)
    await add_version(session, project, "duplicate")
    return project


async def delete_project(session: AsyncSession, storage: LocalStorage, project: Project) -> None:
    """프로젝트와 버전 · 데이터 · 시계열 · 작업 기록 지우기."""
    await ensure_idle(session, project.id)
    await session.execute(delete(Series).where(Series.project_id == project.id))
    await remove_datasets(session, storage, await project_datasets(session, project.id))
    await session.execute(delete(ProjectVersion).where(ProjectVersion.project_id == project.id))
    await session.execute(delete(Job).where(Job.project_id == project.id))
    # 모드별 파일(표 · AI 생성물 · 줄거리)도 함께. 논문 보관함과 비용 장부는 프로젝트와 따로라 남긴다
    import shutil

    for part in (storage.root / "tables" / str(project.id), storage.root / "ai_media" / str(project.id), storage.root / "sims" / str(project.id)):
        shutil.rmtree(part, ignore_errors=True)
    (storage.root / "storyboards" / f"{project.id}.json").unlink(missing_ok=True)
    await session.delete(project)
