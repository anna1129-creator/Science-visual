import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import APP_VERSION
from app.datasets.events import add_event, events_of, release_original
from app.datasets.formats import IMPLEMENTED
from app.datasets.models import Dataset, DatasetEvent
from app.db import utcnow
from app.errors import api_error
from app.projects.models import Project, ProjectVersion
from app.projects.scene import Scene, remap_datasets
from app.projects.schemas import Description, Label, Name
from app.series.models import Series
from app.series.service import series_of_project
from app.storage.local import SHA256, HashMismatch, LocalStorage, TooLarge

FORMAT = "svs-project"
FORMAT_VERSION = 1
JSON_LIMIT = 64 * 1024 * 1024


class BundleEvent(BaseModel):
    """묶음 안 이력."""

    kind: str = Field(max_length=32)
    detail: dict = Field(default_factory=dict)
    created_at: datetime | None = None


class BundleDataset(BaseModel):
    """묶음 안 데이터. 값 정보는 가져온 뒤 다시 검증한다."""

    key: int
    filename: str = Field(min_length=1, max_length=255)
    format: Literal[IMPLEMENTED]
    sha256: str = Field(pattern=SHA256.pattern)
    size: int = Field(ge=0)
    is_sample: bool = False
    mapping: dict | None = None
    events: list[BundleEvent] = Field(default_factory=list, max_length=10000)


class BundleVersion(BaseModel):
    """묶음 안 버전."""

    number: int = Field(ge=1)
    label: Label = ""
    kind: str = Field(max_length=16)
    scene: dict


class BundleProject(BaseModel):
    """묶음의 project.json."""

    name: Name
    description: Description = ""
    scene: dict
    datasets: list[BundleDataset] = Field(default_factory=list, max_length=500)
    versions: list[BundleVersion] = Field(default_factory=list, max_length=1000)
    series: list["BundleSeries"] = Field(default_factory=list, max_length=500)


class BundleSeries(BaseModel):
    """묶음 안 시계열."""

    key: int
    name: Name
    dataset_keys: list[int] = Field(min_length=2, max_length=1000)
    times: list[float | None]
    time_source: Literal["field", "order"]


BundleProject.model_rebuild()


def _aware(value: datetime | None) -> datetime:
    """시간대가 없으면 UTC 로 본다."""
    if value is None:
        return utcnow()
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _json(value) -> str:
    """날짜까지 JSON 으로."""
    return json.dumps(value, ensure_ascii=False, default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v))


async def write_bundle(session: AsyncSession, storage: LocalStorage, project: Project, path: Path) -> None:
    """프로젝트를 zip 하나로: manifest · project.json · originals/."""
    datasets = list(await session.scalars(select(Dataset).where(Dataset.project_id == project.id).order_by(Dataset.id)))
    versions = list(
        await session.scalars(
            select(ProjectVersion).where(ProjectVersion.project_id == project.id).order_by(ProjectVersion.number)
        )
    )
    payload = {
        "name": project.name,
        "description": project.description,
        "scene": project.scene,
        "datasets": [
            {
                "key": d.id,
                "filename": d.filename,
                "format": d.format,
                "sha256": d.sha256,
                "size": d.size,
                "is_sample": d.is_sample,
                "mapping": d.mapping,
                "events": [
                    {"kind": e.kind, "detail": e.detail, "created_at": e.created_at} for e in await events_of(session, d.id)
                ],
            }
            for d in datasets
        ],
        "versions": [{"number": v.number, "label": v.label, "kind": v.kind, "scene": v.scene} for v in versions],
        "series": [
            {"key": s.id, "name": s.name, "dataset_keys": s.dataset_ids, "times": s.times, "time_source": s.time_source}
            for s in await series_of_project(session, project.id)
        ],
    }
    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "app_version": APP_VERSION, "exported_at": utcnow()}
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", _json(manifest))
        zf.writestr("project.json", _json(payload))
        for sha in sorted({d.sha256 for d in datasets}):
            zf.write(storage.original_path(sha), f"originals/{sha}")


def _read_json(zf: zipfile.ZipFile, name: str) -> dict:
    """묶음 안 JSON 하나(크기 제한)."""
    try:
        info = zf.getinfo(name)
    except KeyError:
        raise api_error(422, "bundle_invalid", missing=name) from None
    if info.file_size > JSON_LIMIT:
        raise api_error(422, "bundle_invalid", too_large=name)
    with zf.open(info) as f:
        raw = f.read(JSON_LIMIT + 1)
    try:
        data = json.loads(raw)
    except ValueError:
        raise api_error(422, "bundle_invalid", bad_json=name) from None
    if not isinstance(data, dict):
        raise api_error(422, "bundle_invalid", bad_json=name)
    return data


def read_bundle(path: Path) -> tuple[zipfile.ZipFile, BundleProject]:
    """묶음 열고 겉모양 검사."""
    if not zipfile.is_zipfile(path):
        raise api_error(422, "bundle_invalid", reason="not_zip")
    zf = zipfile.ZipFile(path)
    try:
        manifest = _read_json(zf, "manifest.json")
        if manifest.get("format") != FORMAT:
            raise api_error(422, "bundle_invalid", reason="format")
        if manifest.get("format_version") != FORMAT_VERSION:
            raise api_error(422, "bundle_version_unsupported", version=manifest.get("format_version"))
        try:
            payload = BundleProject.model_validate(_read_json(zf, "project.json"))
        except ValidationError:
            raise api_error(422, "bundle_invalid", reason="project") from None
    except BaseException:
        zf.close()
        raise
    return zf, payload


def _check_scenes(payload: BundleProject) -> None:
    """장면 · 버전이 묶음 안 데이터만 가리키는지."""
    keys = {d.key for d in payload.datasets}
    series_keys = {s.key for s in payload.series}
    if len(keys) != len(payload.datasets) or len(series_keys) != len(payload.series):
        raise api_error(422, "bundle_invalid", reason="duplicate_keys")
    for series in payload.series:
        if not set(series.dataset_keys) <= keys or len(series.times) != len(series.dataset_keys):
            raise api_error(422, "bundle_invalid", reason="series")
    for scene in [payload.scene] + [v.scene for v in payload.versions]:
        try:
            parsed = Scene.model_validate(scene)
        except ValidationError:
            raise api_error(422, "bundle_invalid", reason="scene") from None
        if not parsed.dataset_ids() <= keys:
            raise api_error(422, "bundle_invalid", reason="scene_datasets")
        if not {b.series_id for b in parsed.series_bindings()} <= series_keys:
            raise api_error(422, "bundle_invalid", reason="scene_series")


def store_originals(zf: zipfile.ZipFile, payload: BundleProject, storage: LocalStorage, max_bytes: int) -> list[str]:
    """원본을 꺼내 해시가 맞는지 확인하며 저장. 새로 저장한 해시 목록."""
    stored: list[str] = []
    for dataset in payload.datasets:
        name = f"originals/{dataset.sha256}"
        try:
            info = zf.getinfo(name)
        except KeyError:
            raise api_error(422, "bundle_missing_file", filename=dataset.filename) from None
        existed = storage.has_original(dataset.sha256)
        try:
            with zf.open(info) as src:
                storage.save_stream(src, max_bytes, expected=dataset.sha256)
        except HashMismatch:
            raise api_error(422, "bundle_hash_mismatch", filename=dataset.filename) from None
        except TooLarge:
            raise api_error(413, "file_too_large", max_mb=max_bytes // (1024 * 1024)) from None
        if not existed:
            stored.append(dataset.sha256)
    return stored


async def discard_originals(session: AsyncSession, storage: LocalStorage, shas: list[str]) -> None:
    """가져오기 실패 때 새로 저장한 원본 치우기."""
    for sha in shas:
        await release_original(session, storage, sha)


async def create_from_bundle(session: AsyncSession, payload: BundleProject) -> tuple[Project, list[Dataset]]:
    """묶음 내용으로 프로젝트 · 데이터 · 버전 만들기(검증은 다시)."""
    _check_scenes(payload)
    project = Project(name=payload.name, description=payload.description, scene={}, scene_revision=0)
    session.add(project)
    await session.flush()
    mapping: dict[int, int] = {}
    created: list[Dataset] = []
    for item in payload.datasets:
        dataset = Dataset(
            project_id=project.id,
            filename=item.filename,
            format=item.format,
            sha256=item.sha256,
            size=item.size,
            status="processing",
            is_sample=item.is_sample,
            mapping=item.mapping,
        )
        session.add(dataset)
        await session.flush()
        mapping[item.key] = dataset.id
        created.append(dataset)
        for event in item.events:
            session.add(
                DatasetEvent(dataset_id=dataset.id, kind=event.kind, detail=event.detail, created_at=_aware(event.created_at))
            )
        add_event(session, dataset.id, "imported", source_key=item.key)
    series_map: dict[int, int] = {}
    for item in payload.series:
        series = Series(
            project_id=project.id,
            name=item.name,
            dataset_ids=[mapping[k] for k in item.dataset_keys],
            times=item.times,
            time_source=item.time_source,
        )
        session.add(series)
        await session.flush()
        series_map[item.key] = series.id
    project.scene = remap_datasets(payload.scene, mapping, series_map)
    for version in payload.versions:
        session.add(
            ProjectVersion(
                project_id=project.id,
                number=version.number,
                label=version.label,
                kind=version.kind,
                scene=remap_datasets(version.scene, mapping, series_map),
                scene_revision=0,
            )
        )
    await session.flush()
    return project, created
