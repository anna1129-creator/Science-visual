from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis import convert, filters
from app.analysis.models import Derivation
from app.config import Settings
from app.datasets import display
from app.datasets import vtk_reader as reader
from app.datasets.models import Dataset
from app.db import Database, utcnow
from app.jobs.models import Job
from app.jobs.runner import Hooks, JobRunner, Step
from app.storage.local import LocalStorage

STEP_KEYS = ("load", "compute", "prepare")
DATASET_FILTERS = {
    "threshold": filters.threshold,
    "contour": filters.contour,
    "slice": filters.slice_plane,
    "streamlines": filters.streamlines,
    "surface": filters.surface,
}


def step_load(state: dict) -> None:
    """원본 읽기(VTK 경고는 결과에 남긴다)."""
    mesh, warnings = reader.read_mesh(state["path"], state["ext"])
    state["mesh"] = mesh
    state["issues"] += [{"level": "warning", "code": "vtk_reader_warning", "params": {"message": m}} for m in warnings]


def step_compute(state: dict) -> None:
    """처리 단계를 차례로 적용한 뒤 VTK 계산. 단계마다 방법을 기록한다."""
    params = state["params"]
    mesh, steps = filters.apply_pipeline(state.pop("mesh"), params.pipeline)
    if params.kind == "glyphs":
        state["result"], method = filters.glyph_points(mesh, params)
    elif params.kind == "volume":
        state["result"], method = filters.volume_grid(mesh, params, state["limits"]["voxels"])
    else:
        state["result"], method = DATASET_FILTERS[params.kind](mesh, params)
    state["method"] = {**method, "pipeline": steps} if steps else method


def step_prepare(state: dict) -> None:
    """화면용 배열로 저장."""
    params = state["params"]
    result, method, sha = state.pop("result"), state["method"], state["sha256"]
    if params.kind == "glyphs":
        arrays, manifest = convert.glyph_payload(result, params.vector, sha, method)
        if result["skipped"]:
            state["issues"].append({"level": "warning", "code": "analysis_nonfinite_skipped", "params": {"count": result["skipped"]}})
    elif params.kind == "volume":
        arrays, manifest = convert.volume_payload(result, params.variable, sha, method)
    else:
        arrays, manifest = convert.dataset_payload(result, sha, method, state["limits"]["triangles"])
    if manifest["kind"] == "empty":
        state["issues"].append({"level": "info", "code": "analysis_empty", "params": {}})
        display.clear(state["out_path"])
    else:
        display.save(state["out_path"], arrays)
    if manifest["stride"] > 1:
        state["issues"].append({"level": "info", "code": "analysis_sampled", "params": {"stride": manifest["stride"]}})
    state["display"] = manifest


def steps() -> list[Step]:
    """계산 단계 셋."""
    return [Step("load", step_load), Step("compute", step_compute), Step("prepare", step_prepare)]


def hooks_for(db: Database, derivation_id: int) -> Hooks:
    """끝나면 계산 결과 줄에 쓰기."""

    async def finish(status: str, **fields) -> None:
        """상태 바꾸기."""
        async with db.sessions() as session:
            row = await session.get(Derivation, derivation_id)
            if row is None:
                return
            row.status = status
            row.updated_at = utcnow()
            for name, value in fields.items():
                setattr(row, name, value)
            await session.commit()

    async def on_success(state: dict) -> None:
        await finish("ready", display=state["display"], issues=state["issues"], error=None)

    async def on_failure(state: dict, error: dict) -> None:
        await finish("failed", display=None, issues=state["issues"], error=error)

    async def on_cancel(state: dict) -> None:
        await finish("cancelled", display=None)

    return Hooks(on_success, on_failure, on_cancel)


async def start_derivation(
    session: AsyncSession,
    runner: JobRunner,
    storage: LocalStorage,
    settings: Settings,
    dataset: Dataset,
    derivation: Derivation,
    params,
) -> Job:
    """계산 작업을 만들고 커밋한 뒤 시작."""
    job_steps = steps()
    derivation.status = "processing"
    derivation.error = None
    derivation.display = None
    derivation.updated_at = utcnow()
    job = await runner.create(session, "analysis", job_steps, project_id=dataset.project_id, dataset_id=dataset.id)
    await session.commit()
    state = {
        "path": storage.original_path(dataset.sha256),
        "ext": dataset.format,
        "sha256": dataset.sha256,
        "params": params,
        "out_path": storage.analysis_path(dataset.id, derivation.id),
        "limits": {"triangles": settings.max_display_triangles, "voxels": settings.max_volume_voxels},
        "issues": [],
    }
    runner.start(job.id, job_steps, state, hooks_for(runner.db, derivation.id))
    return job
