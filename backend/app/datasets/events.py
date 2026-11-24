from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.datasets.models import Dataset, DatasetEvent
from app.storage.local import LocalStorage


def add_event(session: AsyncSession, dataset_id: int, kind: str, /, **detail) -> None:
    """데이터 이력 한 줄."""
    session.add(DatasetEvent(dataset_id=dataset_id, kind=kind, detail=detail))


async def events_of(session: AsyncSession, dataset_id: int) -> list[DatasetEvent]:
    """이력(오래된 순)."""
    rows = await session.scalars(
        select(DatasetEvent).where(DatasetEvent.dataset_id == dataset_id).order_by(DatasetEvent.id)
    )
    return list(rows)


async def release_original(session: AsyncSession, storage: LocalStorage, sha256: str) -> bool:
    """더 쓰는 데이터가 없으면 원본 지우기."""
    users = await session.scalar(select(func.count()).select_from(Dataset).where(Dataset.sha256 == sha256))
    if users:
        return False
    storage.delete_original(sha256)
    return True


async def remove_datasets(session: AsyncSession, storage: LocalStorage, datasets: list[Dataset]) -> None:
    """데이터 줄 · 이력 · 파생 파일을 지우고 남는 원본 정리."""
    if not datasets:
        return
    from app.analysis.models import Derivation

    ids = [d.id for d in datasets]
    shas = {d.sha256 for d in datasets}
    await session.execute(delete(Derivation).where(Derivation.dataset_id.in_(ids)))
    await session.execute(delete(DatasetEvent).where(DatasetEvent.dataset_id.in_(ids)))
    await session.execute(delete(Dataset).where(Dataset.id.in_(ids)))
    await session.flush()
    for dataset_id in ids:
        storage.delete_derived(dataset_id)
    for sha in shas:
        await release_original(session, storage, sha)
