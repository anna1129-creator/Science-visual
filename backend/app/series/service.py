from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.datasets.formats import VTK_FORMATS
from app.datasets.models import Dataset
from app.errors import api_error
from app.series.models import Series


def order_members(datasets: list[Dataset]) -> tuple[list[Dataset], list[float | None], str]:
    """파일의 TimeValue 로 정렬. 하나라도 없으면 고른 순서 그대로(물리 시각 없음)."""
    times = [(d.meta or {}).get("time") for d in datasets]
    values = [t["min"] if t and t.get("min") is not None else None for t in times]
    if all(v is not None for v in values):
        if len(set(values)) != len(values):
            raise api_error(422, "series_duplicate_times", times=sorted(values))
        ordered = sorted(zip(values, datasets), key=lambda pair: pair[0])
        return [d for _, d in ordered], [v for v, _ in ordered], "field"
    return list(datasets), [None] * len(datasets), "order"


def _merge(stats: dict | None, variable: dict) -> dict:
    """여러 시각의 최소 · 최대를 합친다."""
    if stats is None:
        out = {"components": variable["components"], "min": list(variable["min"]), "max": list(variable["max"])}
        if "magnitude" in variable:
            out["magnitude"] = dict(variable["magnitude"])
        return out
    pick = lambda a, b, f: b if a is None else a if b is None else f(a, b)  # noqa: E731
    stats["min"] = [pick(a, b, min) for a, b in zip(stats["min"], variable["min"])]
    stats["max"] = [pick(a, b, max) for a, b in zip(stats["max"], variable["max"])]
    if "magnitude" in stats and "magnitude" in variable:
        stats["magnitude"] = {
            "min": pick(stats["magnitude"]["min"], variable["magnitude"]["min"], min),
            "max": pick(stats["magnitude"]["max"], variable["magnitude"]["max"], max),
        }
    return stats


def common_stats(datasets: list[Dataset]) -> dict:
    """모든 시각에 있는 변수만, 모든 시각을 통틀어 최소 · 최대(색 범위를 시간에 따라 바꾸지 않으려고)."""
    if not datasets or any(not d.meta for d in datasets):
        return {}
    per = [{v["key"]: v for v in d.meta.get("variables", [])} for d in datasets]
    keys = set(per[0])
    for variables in per[1:]:
        keys &= set(variables)
    stats: dict[str, dict] = {}
    for key in sorted(keys):
        if len({variables[key]["components"] for variables in per}) != 1:
            continue
        merged = None
        for variables in per:
            merged = _merge(merged, variables[key])
        stats[key] = merged
    return stats


async def members(session: AsyncSession, series: Series) -> list[Dataset]:
    """시계열의 데이터셋(시각 순서)."""
    rows = {d.id: d for d in await session.scalars(select(Dataset).where(Dataset.id.in_(series.dataset_ids)))}
    return [rows[i] for i in series.dataset_ids if i in rows]


async def check_members(session: AsyncSession, project_id: int, dataset_ids: list[int]) -> list[Dataset]:
    """같은 프로젝트의 준비된 VTK 데이터인지."""
    if len(set(dataset_ids)) != len(dataset_ids):
        raise api_error(422, "series_duplicate_members")
    rows = {d.id: d for d in await session.scalars(select(Dataset).where(Dataset.id.in_(dataset_ids)))}
    missing = sorted(i for i in dataset_ids if i not in rows or rows[i].project_id != project_id)
    if missing:
        raise api_error(422, "unknown_dataset", ids=missing)
    datasets = [rows[i] for i in dataset_ids]
    wrong = [d.filename for d in datasets if d.format not in VTK_FORMATS]
    if wrong:
        raise api_error(422, "series_vtk_only", files=wrong)
    busy = [d.filename for d in datasets if d.status != "ready"]
    if busy:
        raise api_error(409, "series_not_ready", files=busy)
    return datasets


async def series_of_project(session: AsyncSession, project_id: int) -> list[Series]:
    """프로젝트의 시계열."""
    return list(await session.scalars(select(Series).where(Series.project_id == project_id).order_by(Series.id)))


async def series_using(session: AsyncSession, dataset: Dataset) -> list[Series]:
    """이 데이터를 쓰는 시계열."""
    return [s for s in await series_of_project(session, dataset.project_id) if dataset.id in s.dataset_ids]
