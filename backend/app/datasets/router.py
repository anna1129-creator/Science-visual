import asyncio
import copy
import csv
import io
from pathlib import PurePath

import numpy as np
from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.datasets import csv_reader, samples
from app.datasets import values as values_module
from app.datasets.issues import DataError
from app.datasets.events import add_event, events_of, release_original, remove_datasets
from app.datasets.formats import IMPLEMENTED, extension
from app.datasets.models import Dataset
from app.datasets.pipeline import start_validation
from app.datasets.schemas import DatasetJob, DatasetOut, EventOut, MappingIn, PreviewOut, SampleIn, UnitsPatch
from app.datasets.units import refresh_report
from app.db import utcnow
from app.deps import get_runner, get_session, get_settings, get_storage
from app.display_io import binary, select_component, step_rows
from app.errors import api_error
from app.jobs.runner import JobRunner, active_jobs
from app.molecules import chirality as molecule_chirality
from app.molecules import reader as molecule_reader
from app.projects.models import Project
from app.projects.scene import Scene
from app.series.service import series_using
from app.storage.local import LocalStorage, TooLarge

router = APIRouter(tags=["datasets"])
PREVIEW_ROWS = 20
PREVIEW_BYTES = 1024 * 1024
FILENAME_LIMIT = 255


def clean_filename(name: str | None) -> str:
    """경로를 떼고 이름만, 255자까지."""
    base = PurePath((name or "").replace("\\", "/")).name.strip()
    if not base:
        return "upload"
    if len(base) <= FILENAME_LIMIT:
        return base
    suffix = PurePath(base).suffix[:16]
    return base[: FILENAME_LIMIT - len(suffix)] + suffix


async def _project(session: AsyncSession, project_id: int) -> Project:
    """프로젝트 찾기."""
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


async def _dataset(session: AsyncSession, dataset_id: int) -> Dataset:
    """데이터 찾기."""
    dataset = await session.get(Dataset, dataset_id)
    if dataset is None:
        raise api_error(404, "dataset_not_found")
    return dataset


def _not_busy(dataset: Dataset) -> None:
    """처리 중이면 거부."""
    if dataset.status == "processing":
        raise api_error(409, "dataset_busy")


async def _register(
    session: AsyncSession,
    runner: JobRunner,
    storage: LocalStorage,
    settings: Settings,
    project: Project,
    filename: str,
    sha256: str,
    size: int,
    event: tuple[str, dict],
    is_sample: bool = False,
) -> dict:
    """데이터 줄 · 이력을 만들고 검증 시작."""
    dataset = Dataset(
        project_id=project.id,
        filename=filename,
        format=extension(filename),
        sha256=sha256,
        size=size,
        status="processing",
        is_sample=is_sample,
    )
    session.add(dataset)
    await session.flush()
    add_event(session, dataset.id, event[0], **event[1])
    job = await start_validation(session, runner, storage, settings, dataset)
    return {"dataset": dataset, "job": job}


@router.post("/projects/{project_id}/datasets", status_code=202, response_model=DatasetJob)
async def upload_dataset(
    project_id: int,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """파일 올리기 → 원본 보관 → 검증 작업."""
    project = await _project(session, project_id)
    filename = clean_filename(file.filename)
    ext = extension(filename)
    if ext not in IMPLEMENTED:
        raise api_error(422, "unsupported_format", ext=ext, supported=list(IMPLEMENTED))
    try:
        sha256, size = await storage.save_upload(file, settings.max_upload_bytes)
    except TooLarge:
        raise api_error(413, "file_too_large", max_mb=settings.max_upload_mb) from None
    if size == 0:
        await release_original(session, storage, sha256)
        raise api_error(422, "file_empty")
    return await _register(
        session, runner, storage, settings, project, filename, sha256, size,
        ("uploaded", {"filename": filename, "size": size, "sha256": sha256}),
    )


@router.post("/projects/{project_id}/samples", status_code=202, response_model=DatasetJob)
async def add_sample(
    project_id: int,
    body: SampleIn,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """해석식 견본 데이터(실제 측정값 아님) 추가."""
    project = await _project(session, project_id)
    info = samples.SAMPLES[body.name]
    content = await asyncio.to_thread(samples.build, body.name, storage.temp_path())
    sha256, size = storage.save_bytes(content)
    return await _register(
        session, runner, storage, settings, project, info["filename"], sha256, size,
        ("sample_generated", {"name": body.name, "formula": info["formula"], "sha256": sha256}),
        is_sample=True,
    )


@router.get("/projects/{project_id}/datasets", response_model=list[DatasetOut])
async def list_datasets(project_id: int, session: AsyncSession = Depends(get_session)):
    """프로젝트의 데이터."""
    await _project(session, project_id)
    rows = await session.scalars(select(Dataset).where(Dataset.project_id == project_id).order_by(Dataset.id))
    return list(rows)


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
async def get_dataset(dataset_id: int, session: AsyncSession = Depends(get_session)):
    """데이터 하나."""
    return await _dataset(session, dataset_id)


@router.delete("/datasets/{dataset_id}", status_code=204)
async def delete_dataset(
    dataset_id: int,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """장면에서 쓰지 않는 데이터만 지운다."""
    dataset = await _dataset(session, dataset_id)
    _not_busy(dataset)
    if await active_jobs(session, dataset.id):
        raise api_error(409, "dataset_busy")
    project = await _project(session, dataset.project_id)
    scene = Scene.model_validate(project.scene)
    users = [o.name for o in scene.objects if o.data is not None and o.data.dataset_id == dataset_id]
    if users:
        raise api_error(409, "dataset_in_use", objects=users)
    in_series = [s.name for s in await series_using(session, dataset)]
    if in_series:
        raise api_error(409, "dataset_in_series", series=in_series)
    await remove_datasets(session, storage, [dataset])
    await session.commit()
    return Response(status_code=204)


@router.get("/datasets/{dataset_id}/events", response_model=list[EventOut])
async def dataset_events(dataset_id: int, session: AsyncSession = Depends(get_session)):
    """데이터 이력."""
    await _dataset(session, dataset_id)
    return await events_of(session, dataset_id)


@router.get("/datasets/{dataset_id}/original")
async def download_original(
    dataset_id: int,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """올린 원본 그대로 받기."""
    dataset = await _dataset(session, dataset_id)
    path = storage.original_path(dataset.sha256)
    if not path.is_file():
        raise api_error(410, "original_missing")
    return FileResponse(path, filename=dataset.filename, media_type="application/octet-stream")


@router.get("/datasets/{dataset_id}/preview", response_model=PreviewOut)
async def preview(
    dataset_id: int,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """CSV 앞 20줄(원본 글 그대로)."""
    dataset = await _dataset(session, dataset_id)
    if dataset.format != "csv":
        raise api_error(422, "preview_not_supported", format=dataset.format)
    if not dataset.meta:
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    with open(storage.original_path(dataset.sha256), "rb") as f:
        head = f.read(PREVIEW_BYTES)
        more = bool(f.read(1))
    text = csv_reader.decode_head(head, dataset.meta["encoding"])
    rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=dataset.meta["delimiter"]) if any(c.strip() for c in r)]
    body = rows[1 : PREVIEW_ROWS + 1]
    return {"columns": rows[0] if rows else [], "rows": body, "truncated": more or len(rows) > PREVIEW_ROWS + 1}


@router.patch("/datasets/{dataset_id}/units", response_model=DatasetOut)
async def set_units(dataset_id: int, body: UnitsPatch, session: AsyncSession = Depends(get_session)):
    """단위를 기록한다. 값은 바꾸지 않는다."""
    dataset = await _dataset(session, dataset_id)
    _not_busy(dataset)
    if not dataset.meta:
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    meta = copy.deepcopy(dataset.meta)
    by_key = {v["key"]: v for v in meta.get("variables", [])}
    unknown = sorted(set(body.variables) - set(by_key))
    if unknown:
        raise api_error(422, "unknown_variable", keys=unknown)
    for key, unit in body.variables.items():
        variable = by_key[key]
        if variable.get("unit") == unit:
            continue
        add_event(session, dataset.id, "unit_changed", key=key, old=variable.get("unit"), new=unit)
        variable["unit"] = unit
        variable["unit_source"] = "user" if unit else None
    if "length_unit" in body.model_fields_set:
        coords = meta["coordinates"]
        if coords.get("length_unit") != body.length_unit:
            add_event(session, dataset.id, "length_unit_changed", old=coords.get("length_unit"), new=body.length_unit)
            coords["length_unit"] = body.length_unit
            coords["length_unit_source"] = "user" if body.length_unit else None
            coords["units_differ"] = None
    dataset.meta = meta
    dataset.report = refresh_report(dataset.report, meta)
    dataset.updated_at = utcnow()
    await session.commit()
    return dataset


@router.put("/datasets/{dataset_id}/mapping", status_code=202, response_model=DatasetJob)
async def set_mapping(
    dataset_id: int,
    body: MappingIn,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """CSV 좌표 열을 직접 고르고 다시 검증."""
    dataset = await _dataset(session, dataset_id)
    _not_busy(dataset)
    if dataset.format != "csv":
        raise api_error(422, "mapping_not_supported", format=dataset.format)
    if not dataset.meta:
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    numeric = {c["name"] for c in dataset.meta["columns"] if c["numeric"]}
    chosen = body.model_dump()
    for axis, name in chosen.items():
        if name is not None and name not in numeric:
            raise api_error(422, "mapping_column_invalid", axis=axis, column=name)
    used = [n for n in chosen.values() if n]
    if len(used) != len(set(used)):
        raise api_error(422, "mapping_duplicate", columns=used)
    add_event(session, dataset.id, "mapping_changed", old=dataset.meta["coordinates"]["columns"], new=chosen)
    dataset.mapping = chosen
    job = await start_validation(session, runner, storage, settings, dataset)
    return {"dataset": dataset, "job": job}


@router.get("/datasets/{dataset_id}/outliers")
async def outliers(
    dataset_id: int,
    variable: str = Query(..., pattern=r"^(point|cell):.+$", max_length=300),
    component: str = Query("magnitude", pattern=r"^(magnitude|[0-8])$"),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """이상값 확인: 원본 전체 값으로 사분위 범위 · z 점수 기준 개수를 계산한다."""
    dataset = await _dataset(session, dataset_id)
    if dataset.status != "ready" or not dataset.meta:
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    if variable not in {v["key"] for v in dataset.meta.get("variables", [])}:
        raise api_error(422, "unknown_variable", keys=[variable])
    chosen = component if component == "magnitude" else int(component)
    try:
        values = await asyncio.to_thread(values_module.original_values, storage.original_path(dataset.sha256), dataset, variable)
        report = values_module.outlier_report(values, chosen)
    except DataError as exc:
        raise api_error(422, exc.code, **exc.params) from None
    return {"dataset_id": dataset.id, "variable": variable, **report}


def _display_file(storage: LocalStorage, dataset: Dataset):
    """표시 파일 열기."""
    if dataset.status != "ready" or not dataset.display:
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    if dataset.display["kind"] not in ("mesh", "points", "molecule"):
        raise api_error(404, "display_unavailable", kind=dataset.display["kind"])
    path = storage.display_path(dataset.id)
    if not path.is_file():
        raise api_error(410, "display_missing")
    return np.load(path)


def _binary(array: np.ndarray, dtype: str, dataset: Dataset, **headers) -> Response:
    """작은 끝(little-endian) 이진 응답."""
    return binary(array, dtype, dataset.display["derived_at"], **headers)


@router.get("/datasets/{dataset_id}/display/positions")
async def display_positions(
    dataset_id: int,
    time_index: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """점 좌표 float32 (origin 기준). CSV 여러 시각이면 time_index 시각의 행만."""
    dataset = await _dataset(session, dataset_id)
    with _display_file(storage, dataset) as data:
        rows = step_rows(data, dataset.display.get("time_steps"), time_index)
        points = data["positions"] if rows is None else data["positions"][rows]
    return _binary(points, "f4", dataset, count=len(points))


@router.get("/datasets/{dataset_id}/display/triangles")
async def display_triangles(
    dataset_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """삼각형 꼭짓점 번호 uint32."""
    dataset = await _dataset(session, dataset_id)
    with _display_file(storage, dataset) as data:
        if "triangles" not in data:
            raise api_error(404, "display_unavailable", kind=dataset.display["kind"])
        tris = data["triangles"]
    return _binary(tris, "u4", dataset, count=len(tris))


@router.get("/datasets/{dataset_id}/display/values/{index}")
async def display_values(
    dataset_id: int,
    index: int,
    component: str = Query("all", pattern=r"^(all|magnitude|[0-8])$"),
    time_index: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """변수 값 float32. 성분 하나 · 크기(magnitude)도 고를 수 있다."""
    dataset = await _dataset(session, dataset_id)
    known = {v["index"] for v in dataset.display.get("variables", [])} if dataset.display else set()
    with _display_file(storage, dataset) as data:
        if index not in known or f"v{index}" not in data:
            raise api_error(404, "variable_not_displayed", index=index)
        rows = step_rows(data, dataset.display.get("time_steps"), time_index)
        values = data[f"v{index}"] if rows is None else data[f"v{index}"][rows]
    values, method = select_component(values, component)
    return _binary(values, "f4", dataset, count=len(values), components=values.shape[1], method=method)


@router.get("/datasets/{dataset_id}/display/molecule")
async def display_molecule(
    dataset_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)
):
    """분자 표시: 원자 번호 · 결합(원자 번호 두 개씩) · 결합 차수. 좌표는 display/positions."""
    dataset = await _dataset(session, dataset_id)
    with _display_file(storage, dataset) as data:
        if "elements" not in data:
            raise api_error(404, "display_unavailable", kind=dataset.display["kind"])
        return {
            "elements": data["elements"].astype(int).tolist(),
            "bonds": data["bonds"].astype(int).reshape(-1).tolist(),
            "orders": [float(v) for v in data["orders"]],
        }


@router.post("/datasets/{dataset_id}/mirror", status_code=202, response_model=DatasetJob)
async def mirror_molecule(
    dataset_id: int,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """거울상 이성질체 파일을 만들어 새 데이터로 올린다(x → −x, 사면체 중심 표시 반전). 원본은 그대로."""
    dataset = await _dataset(session, dataset_id)
    if dataset.format not in molecule_reader.MOLECULE_FORMATS:
        raise api_error(422, "mirror_needs_molecule", format=dataset.format)
    if dataset.status != "ready":
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    project = await _project(session, dataset.project_id)
    path = storage.original_path(dataset.sha256)

    def build() -> tuple[str, bytes]:
        """원본을 읽어 거울상 파일 내용 만들기."""
        mol, _, _ = molecule_reader.read_molecule(path, dataset.format)
        return molecule_chirality.mirrored_file(mol, dataset.format)

    try:
        ext, content = await asyncio.to_thread(build)
    except DataError as exc:
        raise api_error(422, exc.code, **exc.params) from None
    filename = clean_filename(f"{PurePath(dataset.filename).stem}_mirror.{ext}")
    sha256, size = storage.save_bytes(content)
    return await _register(
        session, runner, storage, settings, project, filename, sha256, size,
        (
            "mirror_derived",
            {
                "source": dataset.filename,
                "source_sha256": dataset.sha256,
                "method": "x -> -x reflection of all atom coordinates; tetrahedral stereo tags inverted",
            },
        ),
    )


MAX_FOAM_SPLIT = 500


@router.post("/datasets/{dataset_id}/foam-split", status_code=202, response_model=list[DatasetJob])
async def split_foam(
    dataset_id: int,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """OpenFOAM 케이스를 시각마다 VTU 파일로 나눠 새 데이터로 올리고(셀 값 그대로, TimeValue 포함) 시계열로 묶는다."""
    from app.openfoam import reader as foam

    dataset = await _dataset(session, dataset_id)
    if dataset.format != "zip":
        raise api_error(422, "foam_split_needs_case", format=dataset.format)
    if dataset.status != "ready":
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    times = ((dataset.meta or {}).get("foam") or {}).get("times") or []
    if not times:
        raise api_error(422, "foam_no_times")
    if len(times) > MAX_FOAM_SPLIT:
        raise api_error(422, "foam_too_many_times", count=len(times), limit=MAX_FOAM_SPLIT)
    project = await _project(session, dataset.project_id)
    folder = storage.derived_dir(dataset.id) / "foam_case"

    def build() -> list[tuple[float, bytes]]:
        case = foam.find_case(folder)
        r = foam.open_reader(case)
        out = []
        for t in times:
            mesh = foam.read_time(r, t)
            mesh.field_data["TimeValue"] = np.array([t], dtype=np.float64)
            tmp = storage.temp_path(".vtu")
            tmp.parent.mkdir(parents=True, exist_ok=True)
            try:
                mesh.save(str(tmp), binary=True)
                out.append((t, tmp.read_bytes()))
            finally:
                tmp.unlink(missing_ok=True)
        return out

    try:
        parts = await asyncio.to_thread(build)
    except DataError as exc:
        raise api_error(422, exc.code, **exc.params) from None
    from app.series.models import Series

    stem = PurePath(dataset.filename).stem
    results = []
    for t, content in parts:
        sha256, size = storage.save_bytes(content)
        filename = clean_filename(f"{stem}_t{t:g}.vtu")
        results.append(
            await _register(
                session, runner, storage, settings, project, filename, sha256, size,
                ("foam_time_extracted", {"source": dataset.filename, "source_sha256": dataset.sha256, "time": t}),
            )
        )
    session.add(Series(
        project_id=project.id, name=stem[:120], dataset_ids=[r["dataset"].id for r in results],
        times=[t for t, _ in parts], time_source="field",
    ))
    await session.commit()
    return results
