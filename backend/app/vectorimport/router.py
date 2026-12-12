"""논문 그림 가져오기 API: PDF · SVG 를 올리면 → (PDF 는 쪽 · 영역 고르기) → 선 · 도형 · 글자를 레이어로 편집 문서를 만든다."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, File, Path as PathParam, Query, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError

from app.config import Settings
from app.datasets.router import clean_filename
from app.deps import get_session, get_settings, get_storage
from app.errors import api_error
from app.figures.models import FigureAsset
from app.imageedit.models import ImageDoc
from app.imageedit.schemas import ImageDocOut, ImageEditSpec
from app.lazy import lazy
from app.projects.models import Project
from app.storage.local import LocalStorage, TooLarge
from sqlalchemy.ext.asyncio import AsyncSession

pdf = lazy("app.vectorimport.pdf")
svg = lazy("app.vectorimport.svg")
shapes = lazy("app.vectorimport.shapes")

router = APIRouter(tags=["vector-import"])

SHA = r"^[0-9a-f]{64}$"
MAX_SVG_BYTES = 30 * 1024 * 1024


class Region(BaseModel):
    """쪽 왼쪽 위 기준 비율(0~1)."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0.005, le=1)
    h: float = Field(gt=0.005, le=1)


class ImportIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    page: int = Field(0, ge=0, le=10_000)
    region: Region | None = None


class ImportOut(BaseModel):
    doc: ImageDocOut
    shapes: int
    texts: int
    images: int
    points: int  # 그림 조각으로 만든 작은 모양
    traced: int  # 모양으로 가져온 글자
    skipped: int
    truncated: int


def _kind(head: bytes) -> str | None:
    if head.startswith(b"%PDF-"):
        return "pdf"
    text = head.lstrip(b"\xef\xbb\xbf").lstrip()
    if text.startswith(b"<") and b"<svg" in head:
        return "svg"
    return None


def _head(path, n: int = 4096) -> bytes:
    with open(path, "rb") as f:
        return f.read(n)


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


def _source(storage: LocalStorage, sha256: str):
    if not storage.has_original(sha256):
        raise api_error(404, "vector_source_unknown")
    path = storage.original_path(sha256)
    kind = _kind(_head(path))
    if kind is None:
        raise api_error(422, "vector_source_invalid")
    return path, kind


@router.post("/projects/{project_id}/vector-sources", status_code=201)
async def upload(project_id: int, file: UploadFile = File(...), session: AsyncSession = Depends(get_session),
                 storage: LocalStorage = Depends(get_storage), settings: Settings = Depends(get_settings)):
    """PDF · SVG 원본을 보관하고 쪽 목록을 돌려준다(아직 문서는 만들지 않음)."""
    await _project(session, project_id)
    try:
        sha256, size = await storage.save_upload(file, settings.max_upload_bytes)
    except TooLarge:
        raise api_error(413, "file_too_large", max_mb=settings.max_upload_mb) from None
    path = storage.original_path(sha256)
    kind = _kind(await asyncio.to_thread(_head, path))
    if kind is None:
        raise api_error(422, "vector_source_invalid")
    if kind == "svg" and size > MAX_SVG_BYTES:
        raise api_error(413, "file_too_large", max_mb=MAX_SVG_BYTES // (1024 * 1024))
    pages: list[dict] = [{"width": 0, "height": 0}]
    if kind == "pdf":
        try:
            pages = await asyncio.to_thread(pdf.pages, path)
        except pdf.PdfUnsupported:
            raise api_error(422, "figure_pdf_unsupported") from None
        except pdf.PdfInvalid:
            raise api_error(422, "vector_source_invalid") from None
    return {"sha256": sha256, "kind": kind, "filename": clean_filename(file.filename), "pages": pages}


@router.get("/projects/{project_id}/vector-sources/{sha256}/figures")
async def find_figures(project_id: int, sha256: str = PathParam(pattern=SHA), session: AsyncSession = Depends(get_session),
                       storage: LocalStorage = Depends(get_storage)):
    """논문 PDF 에서 그림이 있을 만한 자리들. 못 찾으면 빈 목록(사용자가 직접 고른다)."""
    await _project(session, project_id)
    path, kind = _source(storage, sha256)
    if kind != "pdf":
        return []
    try:
        return await asyncio.to_thread(pdf.figures, path)
    except pdf.PdfUnsupported:
        raise api_error(422, "figure_pdf_unsupported") from None
    except pdf.PdfInvalid:
        raise api_error(422, "vector_source_invalid") from None


@router.get("/projects/{project_id}/vector-sources/{sha256}/pages/{index}.png")
async def page_preview(project_id: int, index: int, sha256: str = PathParam(pattern=SHA), size: int = Query(1400, ge=100, le=2400), session: AsyncSession = Depends(get_session),
                       storage: LocalStorage = Depends(get_storage)):
    """PDF 쪽 미리 보기(영역을 고를 때)."""
    await _project(session, project_id)
    path, kind = _source(storage, sha256)
    if kind != "pdf":
        raise api_error(422, "vector_source_invalid")
    try:
        body = await asyncio.to_thread(pdf.preview_png, path, index, size)
    except pdf.PdfUnsupported:
        raise api_error(422, "figure_pdf_unsupported") from None
    except pdf.PdfInvalid:
        raise api_error(422, "vector_page_unknown", page=index + 1) from None
    return Response(body, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/projects/{project_id}/vector-sources/{sha256}/region.png")
async def region_preview(project_id: int, sha256: str = PathParam(pattern=SHA), page: int = Query(0, ge=0, le=10_000), x: float = Query(0, ge=0, le=1),
                         y: float = Query(0, ge=0, le=1), w: float = Query(1, gt=0, le=1), h: float = Query(1, gt=0, le=1), width: int = Query(1600, ge=100, le=3000),
                         session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)):
    """원본에서 가져온 영역 그대로(편집기의 원본 보기)."""
    await _project(session, project_id)
    path, kind = _source(storage, sha256)
    if kind == "svg":  # 화면이 img 로만 쓴다. 주소를 직접 열어도 스크립트가 돌지 않게 막는다
        return Response(await asyncio.to_thread(path.read_bytes), media_type="image/svg+xml",
                        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox", "Cache-Control": "private, max-age=3600"})
    try:
        body = await asyncio.to_thread(pdf.region_png, path, page, (x, y, w, h), width)
    except pdf.PdfUnsupported:
        raise api_error(422, "figure_pdf_unsupported") from None
    except pdf.PdfInvalid:
        raise api_error(422, "vector_page_unknown", page=page + 1) from None
    return Response(body, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/projects/{project_id}/vector-sources/{sha256}/import", status_code=201, response_model=ImportOut)
async def import_shapes(project_id: int, body: ImportIn, sha256: str = PathParam(pattern=SHA), session: AsyncSession = Depends(get_session),
                        storage: LocalStorage = Depends(get_storage)):
    """고른 쪽(영역)의 모양을 레이어로 꺼내 편집 문서를 만든다. 바탕 그림(바탕색)과 그림 조각(사진 · 점이 많은 부분)은 새 이미지로 보관."""
    await _project(session, project_id)
    path, kind = _source(storage, sha256)

    region = (body.region.x, body.region.y, min(body.region.w, 1 - body.region.x), min(body.region.h, 1 - body.region.y)) if body.region and kind == "pdf" else None

    def run():
        if kind == "pdf":
            got = pdf.extract(path, body.page, region)
        else:
            got = svg.extract(path.read_bytes())
        for layer in got.layers:
            if layer["kind"] == "image":
                layer["src"], _ = storage.save_bytes(layer.pop("png"))
        return got, shapes.base_png(got)

    try:
        got, png = await asyncio.to_thread(run)
    except pdf.PdfUnsupported:
        raise api_error(422, "figure_pdf_unsupported") from None
    except pdf.PdfInvalid:
        raise api_error(422, "vector_page_unknown", page=body.page + 1) from None
    except svg.SvgInvalid:
        raise api_error(422, "vector_source_invalid") from None
    if not got.layers and not got.images:
        raise api_error(422, "vector_nothing_found")
    origin = {"sha256": sha256, "page": body.page if kind == "pdf" else 0, "region": region and list(region), "points": got.points, "traced": got.traced,
              "skipped": got.skipped, "truncated": got.truncated}
    try:
        spec = ImageEditSpec.model_validate({"content": "illustration", "layers": got.layers, "dpi": got.dpi, "origin": origin}).model_dump()
    except ValidationError:
        raise api_error(422, "vector_import_failed") from None
    base_sha, size = await asyncio.to_thread(storage.save_bytes, png)
    asset = FigureAsset(project_id=project_id, filename=(body.name[:100] or "figure") + ".png", sha256=base_sha, size=size,
                        width=got.width, height=got.height)
    session.add(asset)
    await session.flush()
    doc = ImageDoc(project_id=project_id, asset_id=asset.id, name=body.name, spec=spec)
    session.add(doc)
    await session.commit()
    texts = sum(1 for layer in got.layers if layer["kind"] == "text")
    images = sum(1 for layer in got.layers if layer["kind"] == "image")
    return {"doc": ImageDocOut.model_validate(doc), "shapes": len(got.layers) - texts - images, "texts": texts, "images": images + len(got.images),
            "points": got.points, "traced": got.traced, "skipped": got.skipped, "truncated": got.truncated}
