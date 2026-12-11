import asyncio
import base64
import io

import numpy as np
from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.lazy import lazy
from app.config import Settings
from app.datasets.router import clean_filename
from app.db import utcnow
from app.deps import get_session, get_settings, get_storage
from app.errors import api_error
from app.figures import pdf_page
from app.figures.models import Figure, FigureAsset
from app.figures.schemas import AssetOut, FigureIn, FigureOut, FigureSpec, PreviewOut
from app.projects.models import Project
from app.render.models import Render
from app.storage.local import LocalStorage, TooLarge

compose = lazy("app.figures.compose")

router = APIRouter(tags=["figures"])
IMAGE_FORMATS = {"PNG", "JPEG", "TIFF"}
MAX_IMAGE_PIXELS = 100_000_000
PREVIEW_WIDTH = 1000


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


async def _figure(session: AsyncSession, figure_id: int) -> Figure:
    figure = await session.get(Figure, figure_id)
    if figure is None:
        raise api_error(404, "figure_not_found")
    return figure


@router.get("/projects/{project_id}/figures", response_model=list[FigureOut])
async def list_figures(project_id: int, session: AsyncSession = Depends(get_session)):
    """프로젝트의 그림들."""
    await _project(session, project_id)
    return list(await session.scalars(select(Figure).where(Figure.project_id == project_id).order_by(Figure.id)))


@router.get("/figures", response_model=list[FigureOut])
async def all_figures(session: AsyncSession = Depends(get_session)):
    """모든 그림(최근 고친 것부터)."""
    return list(await session.scalars(select(Figure).order_by(Figure.updated_at.desc())))


@router.post("/projects/{project_id}/figures", status_code=201, response_model=FigureOut)
async def create_figure(project_id: int, body: FigureIn, session: AsyncSession = Depends(get_session)):
    """새 그림."""
    await _project(session, project_id)
    figure = Figure(project_id=project_id, name=body.name, spec=body.spec.model_dump())
    session.add(figure)
    await session.commit()
    return figure


@router.get("/figures/{figure_id}", response_model=FigureOut)
async def get_figure(figure_id: int, session: AsyncSession = Depends(get_session)):
    return await _figure(session, figure_id)


@router.put("/figures/{figure_id}", response_model=FigureOut)
async def save_figure(figure_id: int, body: FigureIn, session: AsyncSession = Depends(get_session)):
    """이름 · 설정 저장."""
    figure = await _figure(session, figure_id)
    await _check_sources(session, figure.project_id, body.spec)
    figure.name = body.name
    figure.spec = body.spec.model_dump()
    figure.updated_at = utcnow()
    await session.commit()
    return figure


@router.delete("/figures/{figure_id}", status_code=204)
async def delete_figure(figure_id: int, session: AsyncSession = Depends(get_session)):
    figure = await _figure(session, figure_id)
    await session.delete(figure)
    await session.commit()


async def _check_sources(session: AsyncSession, project_id: int, spec: FigureSpec) -> None:
    """패널이 가리키는 렌더 · 이미지가 이 프로젝트 것이어야 한다."""
    for panel in spec.panels:
        source = panel.source
        if source.kind == "render":
            render = await session.get(Render, source.render_id)
            if render is None or render.project_id != project_id:
                raise api_error(422, "figure_render_unknown", render_id=source.render_id)
            if render.status != "ready" or not render.settings.get("still"):
                raise api_error(422, "figure_render_not_still", render_id=source.render_id)
        if source.kind == "image":
            asset = await session.get(FigureAsset, source.asset_id)
            if asset is None or asset.project_id != project_id:
                raise api_error(422, "figure_asset_unknown", asset_id=source.asset_id)


@router.post("/projects/{project_id}/figure-assets", status_code=201, response_model=AssetOut)
async def upload_asset(
    project_id: int,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    settings: Settings = Depends(get_settings),
):
    """그림에 넣을 이미지(PNG · JPEG · TIFF, PDF 는 첫 쪽을 PNG 로). 내용을 열어 확인하고 원본은 읽기 전용으로 둔다."""
    await _project(session, project_id)
    try:
        sha256, size = await storage.save_upload(file, settings.max_upload_bytes)
    except TooLarge:
        raise api_error(413, "file_too_large", max_mb=settings.max_upload_mb) from None
    path = storage.original_path(sha256)
    filename = clean_filename(file.filename)
    if await asyncio.to_thread(pdf_page.is_pdf, path):
        # PDF 그림: 첫 쪽을 300 dpi PNG 로 그려 그 PNG 를 그림으로 쓴다(원본 PDF 는 보관된 채로 둠)
        try:
            png, _, _ = await asyncio.to_thread(pdf_page.first_page_png, path)
        except pdf_page.PdfUnsupported:
            raise api_error(422, "figure_pdf_unsupported") from None
        except pdf_page.PdfInvalid:
            raise api_error(422, "figure_image_invalid") from None
        sha256, size = await asyncio.to_thread(storage.save_bytes, png)
        path = storage.original_path(sha256)
        filename = (filename.rsplit(".", 1)[0] or "figure") + ".png"

    def inspect() -> tuple[str, int, int]:
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            return image.format, image.width, image.height

    try:
        kind, width, height = await asyncio.to_thread(inspect)
    except Exception:
        raise api_error(422, "figure_image_invalid") from None
    if kind not in IMAGE_FORMATS:
        raise api_error(422, "figure_image_invalid")
    asset = FigureAsset(project_id=project_id, filename=filename, sha256=sha256, size=size, width=width, height=height)
    session.add(asset)
    await session.commit()
    return asset


@router.get("/projects/{project_id}/figure-assets", response_model=list[AssetOut])
async def list_assets(project_id: int, session: AsyncSession = Depends(get_session)):
    await _project(session, project_id)
    return list(await session.scalars(select(FigureAsset).where(FigureAsset.project_id == project_id).order_by(FigureAsset.id)))


async def _images(session: AsyncSession, storage: LocalStorage, figure: Figure) -> dict[str, dict]:
    """패널마다 이미지 배열과 축척 · 색 막대 정보(파일 읽기는 스레드에서)."""
    spec = figure.spec
    jobs = {}
    for panel in spec["panels"]:
        source = panel["source"]
        if source["kind"] == "render":
            render = await session.get(Render, source["render_id"])
            if render is None or render.status != "ready" or not render.outputs:
                continue
            report = render.report or {}
            jobs[panel["id"]] = {
                "path": storage.render_dir(render.id) / render.outputs[0]["filename"],
                "pixel_size": report.get("pixel_size"),
                "unit": report.get("length_unit"),
                "projection": report.get("projection", "perspective"),
                "colorbars": report.get("colorbars", []),
            }
        elif source["kind"] == "image":
            asset = await session.get(FigureAsset, source["asset_id"])
            if asset is None:
                continue
            jobs[panel["id"]] = {
                "path": storage.original_path(asset.sha256),
                "pixel_size": source.get("pixel_size"),
                "unit": source.get("unit"),
                "projection": "orthographic",
                "colorbars": [],
            }

    def load() -> dict[str, dict]:
        out = {}
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        for panel_id, item in jobs.items():
            if not item["path"].is_file():
                continue
            with Image.open(item["path"]) as image:
                array = np.asarray(image)
            out[panel_id] = {**item, "array": compose.to_rgb(array)}
        return out

    return await asyncio.to_thread(load)


@router.post("/figures/{figure_id}/preview", response_model=PreviewOut)
async def preview(figure_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)):
    """미리 보기(가로 약 1000픽셀 PNG)와 패널 위치."""
    figure = await _figure(session, figure_id)
    images = await _images(session, storage, figure)
    dpi = max(20, round(PREVIEW_WIDTH / (figure.spec["width_mm"] / 25.4)))
    content, boxes, warnings = await asyncio.to_thread(compose.compose, figure.spec, images, "png", dpi)
    with Image.open(io.BytesIO(content)) as image:
        width, height = image.size
    return {"image": base64.b64encode(content).decode(), "width": width, "height": height, "panels": boxes, "warnings": warnings}


@router.get("/figures/{figure_id}/export")
async def export(
    figure_id: int,
    format: str = Query("pdf", pattern="^(png|tiff|svg|pdf)$"),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
):
    """내보내기: PNG · TIFF(설정한 dpi) · SVG · PDF(글자 · 막대는 벡터)."""
    figure = await _figure(session, figure_id)
    images = await _images(session, storage, figure)
    content, _, warnings = await asyncio.to_thread(compose.compose, figure.spec, images, format)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in figure.name)[:60] or "figure"
    headers = {"Content-Disposition": f'attachment; filename="{safe}.{format if format != "tiff" else "tif"}"',
               "X-SVS-Warnings": ",".join(w["code"] for w in warnings)}
    return Response(content=content, media_type=compose.MEDIA[format], headers=headers)
