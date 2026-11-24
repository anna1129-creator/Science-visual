import numpy as np
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.checks import check_params
from app.analysis.models import Derivation
from app.analysis.params import params_hash
from app.analysis.pipeline import start_derivation
from app.analysis.schemas import AnalysisIn, DerivationJob, DerivationOut
from app.config import Settings
from app.datasets.models import Dataset
from app.deps import get_runner, get_session, get_settings, get_storage
from app.display_io import binary, select_component
from app.errors import api_error
from app.jobs.runner import JobRunner
from app.storage.local import LocalStorage

router = APIRouter(tags=["analyses"])


@router.post("/datasets/{dataset_id}/analyses", status_code=202, response_model=DerivationJob)
async def request_analysis(
    dataset_id: int,
    body: AnalysisIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """계산 요청. 같은 원본 · 같은 설정이면 이미 있는 결과를 돌려준다(200).

    같은 요청이 동시에 와도 한 번만 계산하도록, 찾기부터 저장까지 잠금 안에서 한다.
    """
    async with request.app.state.analysis_lock:
        dataset = await session.get(Dataset, dataset_id)
        if dataset is None:
            raise api_error(404, "dataset_not_found")
        params = body.params
        check_params(dataset, params)
        key = params_hash(params)
        existing = await session.scalar(
            select(Derivation).where(
                Derivation.dataset_id == dataset.id,
                Derivation.params_hash == key,
                Derivation.source_sha256 == dataset.sha256,
            )
        )
        if existing is not None and existing.status in ("ready", "processing"):
            response.status_code = 200
            return {"derivation": existing, "job": None}
        derivation = existing or Derivation(
            project_id=dataset.project_id,
            dataset_id=dataset.id,
            kind=params.kind,
            params=params.model_dump(),
            params_hash=key,
            source_sha256=dataset.sha256,
            issues=[],
        )
        session.add(derivation)
        await session.flush()
        job = await start_derivation(session, runner, storage, settings, dataset, derivation, params)
    return {"derivation": derivation, "job": job}


async def _derivation(session: AsyncSession, derivation_id: int) -> Derivation:
    """계산 결과 찾기."""
    derivation = await session.get(Derivation, derivation_id)
    if derivation is None:
        raise api_error(404, "analysis_not_found")
    return derivation


@router.get("/analyses/{derivation_id}", response_model=DerivationOut)
async def get_analysis(derivation_id: int, session: AsyncSession = Depends(get_session)):
    """계산 결과 하나."""
    return await _derivation(session, derivation_id)


def _file(storage: LocalStorage, derivation: Derivation, *kinds: str):
    """결과 파일 열기."""
    if derivation.status != "ready" or not derivation.display:
        raise api_error(409, "analysis_not_ready", status=derivation.status)
    if derivation.display["kind"] not in kinds:
        raise api_error(404, "display_unavailable", kind=derivation.display["kind"])
    path = storage.analysis_path(derivation.dataset_id, derivation.id)
    if not path.is_file():
        raise api_error(410, "display_missing")
    return np.load(path)


def _send(array: np.ndarray, dtype: str, derivation: Derivation, **headers) -> Response:
    """이진 응답."""
    return binary(array, dtype, derivation.display["derived_at"], **headers)


@router.get("/analyses/{derivation_id}/display/positions")
async def analysis_positions(
    derivation_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """점 좌표 float32 (origin 기준)."""
    derivation = await _derivation(session, derivation_id)
    with _file(storage, derivation, "mesh", "lines", "points", "glyphs") as data:
        points = data["positions"]
    return _send(points, "f4", derivation, count=len(points))


@router.get("/analyses/{derivation_id}/display/triangles")
async def analysis_triangles(
    derivation_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """삼각형 uint32."""
    derivation = await _derivation(session, derivation_id)
    with _file(storage, derivation, "mesh") as data:
        tris = data["triangles"]
    return _send(tris, "u4", derivation, count=len(tris))


@router.get("/analyses/{derivation_id}/display/segments")
async def analysis_segments(
    derivation_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """선분 (시작, 끝) uint32."""
    derivation = await _derivation(session, derivation_id)
    with _file(storage, derivation, "lines") as data:
        segments = data["segments"]
    return _send(segments, "u4", derivation, count=len(segments))


@router.get("/analyses/{derivation_id}/display/values/{index}")
async def analysis_values(
    derivation_id: int,
    index: int,
    component: str = Query("all", pattern=r"^(all|magnitude|[0-8])$"),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """결과 변수 값 float32."""
    derivation = await _derivation(session, derivation_id)
    known = {v["index"] for v in (derivation.display or {}).get("variables", [])}
    with _file(storage, derivation, "mesh", "lines", "points", "glyphs") as data:
        if index not in known or f"v{index}" not in data:
            raise api_error(404, "variable_not_displayed", index=index)
        values = data[f"v{index}"]
    values, method = select_component(values, component)
    return _send(values, "f4", derivation, count=len(values), components=values.shape[1], method=method)


@router.get("/analyses/{derivation_id}/display/volume")
async def analysis_volume(
    derivation_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """볼륨 격자 float32 (x 가 가장 빨리 바뀜)."""
    derivation = await _derivation(session, derivation_id)
    with _file(storage, derivation, "volume") as data:
        values = data["volume"]
    dims = derivation.display["volume"]["dimensions"]
    return _send(values, "f4", derivation, count=len(values), dimensions="x".join(str(d) for d in dims))
