from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.datasets import csv_steps, vtk_steps
from app.molecules import steps as molecule_steps
from app.molecules.reader import MOLECULE_FORMATS
from app.openfoam import steps as foam_steps
from app.datasets.events import add_event
from app.datasets.issues import DataError, Issues
from app.datasets.models import Dataset
from app.db import Database, utcnow
from app.jobs.models import Job
from app.jobs.runner import Hooks, JobRunner, Step
from app.storage.local import LocalStorage

STEP_KEYS = ("file", "structure", "variables", "units", "time", "preview")


def _tracked(key: str, run):
    """단계 결과(ok · warning · error)를 남기는 감싸기."""

    def tracked(state: dict) -> None:
        """단계 실행."""
        before = len(state["issues"].items)
        try:
            run(state)
        except DataError:
            state["steps"][key] = "error"
            raise
        fresh = state["issues"].items[before:]
        state["steps"][key] = "warning" if any(i["level"] == "warning" for i in fresh) else "ok"

    return tracked


def steps_for(fmt: str) -> list[Step]:
    """형식에 맞는 검증 단계 여섯 개."""
    module = (
        csv_steps if fmt == "csv"
        else molecule_steps if fmt in MOLECULE_FORMATS
        else foam_steps if fmt == "zip"
        else vtk_steps
    )
    return [Step(key, _tracked(key, getattr(module, f"step_{key}"))) for key in STEP_KEYS]


def new_state(dataset: Dataset, storage: LocalStorage, settings: Settings) -> dict:
    """작업 스레드가 쓰는 상태. DB 는 만지지 않는다."""
    return {
        "dataset_id": dataset.id,
        "path": storage.original_path(dataset.sha256),
        "ext": dataset.format,
        "sha256": dataset.sha256,
        "mapping": dataset.mapping,
        "display_path": storage.display_path(dataset.id),
        "limits": {"points": settings.max_display_points, "triangles": settings.max_display_triangles},
        "issues": Issues(),
        "steps": {key: "pending" for key in STEP_KEYS},
    }


def report_of(state: dict, error: dict | None = None) -> dict:
    """검증 보고서."""
    issues = list(state["issues"].items)
    if error is not None:
        issues.append({"level": "error", "code": error["code"], "params": error["params"]})
    return {"steps": dict(state["steps"]), "issues": issues}


def _counts(report: dict) -> dict:
    """수준별 문제 개수."""
    counts = {"error": 0, "warning": 0, "info": 0}
    for issue in report["issues"]:
        counts[issue["level"]] += 1
    return counts


def hooks_for(db: Database, dataset_id: int) -> Hooks:
    """작업이 끝나면 데이터 줄에 결과 쓰기."""

    async def on_success(state: dict) -> None:
        """검증 성공."""
        async with db.sessions() as session:
            dataset = await session.get(Dataset, dataset_id)
            if dataset is None:
                return
            report = report_of(state)
            dataset.meta = state["meta"]
            dataset.report = report
            dataset.display = state["display"]
            dataset.status = "ready"
            dataset.updated_at = utcnow()
            add_event(session, dataset_id, "validated", issues=_counts(report))
            display = state["display"]
            add_event(
                session,
                dataset_id,
                "display_derived",
                kind=display["kind"],
                method=display["method"],
                stride=display["stride"],
                precision=display["precision"],
            )
            await session.commit()

    async def on_failure(state: dict, error: dict) -> None:
        """검증 실패."""
        async with db.sessions() as session:
            dataset = await session.get(Dataset, dataset_id)
            if dataset is None:
                return
            dataset.report = report_of(state, error)
            dataset.display = None
            dataset.status = "failed"
            dataset.updated_at = utcnow()
            add_event(session, dataset_id, "validation_failed", code=error["code"])
            await session.commit()

    async def on_cancel(state: dict) -> None:
        """검증 취소."""
        async with db.sessions() as session:
            dataset = await session.get(Dataset, dataset_id)
            if dataset is None:
                return
            dataset.report = report_of(state)
            dataset.display = None
            dataset.status = "cancelled"
            dataset.updated_at = utcnow()
            add_event(session, dataset_id, "validation_cancelled")
            await session.commit()

    return Hooks(on_success, on_failure, on_cancel)


async def start_validation(
    session: AsyncSession, runner: JobRunner, storage: LocalStorage, settings: Settings, dataset: Dataset
) -> Job:
    """검증 작업을 만들고 커밋한 뒤 시작."""
    steps = steps_for(dataset.format)
    dataset.status = "processing"
    dataset.display = None
    dataset.updated_at = utcnow()
    job = await runner.create(session, "validate", steps, project_id=dataset.project_id, dataset_id=dataset.id)
    await session.commit()
    runner.start(job.id, steps, new_state(dataset, storage, settings), hooks_for(runner.db, dataset.id))
    return job
