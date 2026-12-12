"""그림 파일 편집 API: 문서 만들기 · 목록 · 저장 · 원본(PNG) · 내보내기(PNG · TIFF · SVG · PDF · 편집 기록 JSON)."""

import asyncio
import json

from fastapi import APIRouter, Depends, Path as PathParam, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.lazy import lazy
from app.db import utcnow
from app.deps import get_session, get_storage
from app.errors import api_error
from app.figures.models import FigureAsset
from app.imageedit import pixels
from app.imageedit.models import ImageDoc
from app.imageedit.schemas import ID, LOCKED_CONTENT, ImageDocIn, ImageDocOut, ImageDocSave, ImageEditSpec
from app.projects.models import Project
from app.storage.local import LocalStorage

render = lazy("app.imageedit.render")

router = APIRouter(tags=["image-edit"])


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


async def _doc(session: AsyncSession, doc_id: int) -> ImageDoc:
    doc = await session.get(ImageDoc, doc_id)
    if doc is None:
        raise api_error(404, "image_doc_not_found", id=doc_id)
    return doc


async def _asset(session: AsyncSession, project_id: int, asset_id: int) -> FigureAsset:
    asset = await session.get(FigureAsset, asset_id)
    if asset is None or asset.project_id != project_id:
        raise api_error(422, "figure_asset_unknown", asset_id=asset_id)
    return asset


def venue_of(project: Project) -> str | None:
    """프로젝트에 정한 제출처(없으면 None)."""
    return ((project.scene or {}).get("publication") or {}).get("venue")


@router.post("/projects/{project_id}/image-docs", status_code=201, response_model=ImageDocOut)
async def create(project_id: int, body: ImageDocIn, session: AsyncSession = Depends(get_session)):
    """올린 이미지(figure-assets)로 편집 문서를 만든다."""
    await _project(session, project_id)
    await _asset(session, project_id, body.asset_id)
    doc = ImageDoc(project_id=project_id, asset_id=body.asset_id, name=body.name, spec=ImageEditSpec().model_dump())
    session.add(doc)
    await session.commit()
    return doc


@router.get("/projects/{project_id}/image-docs", response_model=list[ImageDocOut])
async def list_project(project_id: int, session: AsyncSession = Depends(get_session)):
    await _project(session, project_id)
    return list(await session.scalars(select(ImageDoc).where(ImageDoc.project_id == project_id).order_by(ImageDoc.id)))


@router.get("/image-docs", response_model=list[ImageDocOut])
async def list_all(session: AsyncSession = Depends(get_session)):
    return list(await session.scalars(select(ImageDoc).order_by(ImageDoc.updated_at.desc())))


@router.get("/image-docs/{doc_id}", response_model=ImageDocOut)
async def get(doc_id: int, session: AsyncSession = Depends(get_session)):
    return await _doc(session, doc_id)


@router.put("/image-docs/{doc_id}", response_model=ImageDocOut)
async def save(doc_id: int, body: ImageDocSave, session: AsyncSession = Depends(get_session)):
    """이름 · 편집 사양 저장. 부분 보정이 있어도 저장은 된다(내보낼 때 제출처 규정을 검사)."""
    doc = await _doc(session, doc_id)
    doc.name = body.name
    doc.spec = body.spec.model_dump()
    doc.updated_at = utcnow()
    await session.commit()
    return doc


@router.delete("/image-docs/{doc_id}", status_code=204)
async def delete(doc_id: int, session: AsyncSession = Depends(get_session)):
    doc = await _doc(session, doc_id)
    await session.delete(doc)
    await session.commit()
    return Response(status_code=204)


@router.get("/image-docs/{doc_id}/source")
async def source(doc_id: int, session: AsyncSession = Depends(get_session), storage: LocalStorage = Depends(get_storage)):
    """편집 전 원본을 화면용 8비트 PNG 로(원본 파일은 그대로). 변환 경고는 X-Image-Warnings 머리글에."""
    doc = await _doc(session, doc_id)
    asset = await _asset(session, doc.project_id, doc.asset_id)
    path = storage.original_path(asset.sha256)
    body, info = await asyncio.to_thread(lambda: (render.source_png(path), render.load(path)[1]))
    return Response(body, media_type="image/png", headers={"X-Image-Warnings": ",".join(info["warnings"]), "Cache-Control": "no-store",
                                                          "Access-Control-Expose-Headers": "X-Image-Warnings"})


def layer_image(storage: LocalStorage, sha256: str) -> bytes:
    """그림 조각(PNG) 읽기. 없거나 PNG 가 아니면 ValueError."""
    if not storage.has_original(sha256):
        raise ValueError("layer image not found")
    data = storage.original_path(sha256).read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("layer image is not a png")
    return data


@router.get("/projects/{project_id}/layer-images/{sha256}")
async def get_layer_image(project_id: int, sha256: str = PathParam(pattern=r"^[0-9a-f]{64}$"), session: AsyncSession = Depends(get_session),
                          storage: LocalStorage = Depends(get_storage)):
    """그림 조각 레이어의 픽셀. 내용이 해시로 정해져 있어 오래 보관해도 된다."""
    await _project(session, project_id)
    try:
        body = await asyncio.to_thread(layer_image, storage, sha256)
    except ValueError:
        raise api_error(404, "layer_image_not_found") from None
    return Response(body, media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.post("/projects/{project_id}/layer-images/{sha256}/split")
async def split_layer_image(project_id: int, sha256: str = PathParam(pattern=r"^[0-9a-f]{64}$"), session: AsyncSession = Depends(get_session),
                            storage: LocalStorage = Depends(get_storage)) -> list[dict]:
    """사진 한 장에 든 여러 칸을 흰 틈에서 나눈다. 칸마다 {src, 왼쪽 위 · 폭 · 높이(사진에 대한 비율)}. 나눌 수 없으면 빈 목록."""
    await _project(session, project_id)

    def work() -> list[dict]:
        from app.imageedit import panels

        data = layer_image(storage, sha256)
        width, height = pixels.png_size(data)
        return [{"src": storage.save_bytes(png)[0], "x": x0 / width, "y": y0 / height, "w": (x1 - x0) / width, "h": (y1 - y0) / height}
                for png, (x0, y0, x1, y1) in panels.split(data)]

    try:
        return await asyncio.to_thread(work)
    except ValueError:
        raise api_error(404, "layer_image_not_found") from None


@router.post("/projects/{project_id}/layer-images/{sha256}/take-apart")
async def take_apart_layer_image(project_id: int, sha256: str = PathParam(pattern=r"^[0-9a-f]{64}$"), session: AsyncSession = Depends(get_session),
                                 storage: LocalStorage = Depends(get_storage)) -> dict:
    """한 장으로 붙은 모식도를 물체 · 화살표 · 글자 줄로 뗀다(AI 없음). 자리와 길이는 사진에 대한 비율. 나눌 수 없으면 빈 목록."""
    await _project(session, project_id)

    def work() -> dict:
        from app.imageedit import pieces

        data = layer_image(storage, sha256)
        width, height = pixels.png_size(data)
        got = pieces.take_apart(data)
        if got is None:
            return {"pieces": [], "arrows": [], "scenes": 0}
        return {
            "pieces": [{"src": storage.save_bytes(png)[0], "kind": p.kind, "scene": p.scene, "x": p.box[0] / width, "y": p.box[1] / height,
                        "w": (p.box[2] - p.box[0]) / width, "h": (p.box[3] - p.box[1]) / height,
                        "tall": p.tall / height, "bold": p.bold, "color": p.color, "caption": p.caption} for png, p in got["pieces"]],
            "arrows": [{"x1": a.tail[0] / width, "y1": a.tail[1] / height, "x2": a.tip[0] / width, "y2": a.tip[1] / height, "width": a.width / height,
                        "head": a.head / height, "both": a.both, "color": a.color, "scene": a.scene, "start": a.start} for a in got["arrows"]],
            "scenes": got["scenes"],
        }

    try:
        return await asyncio.to_thread(work)
    except ValueError:
        raise api_error(404, "layer_image_not_found") from None


@router.get("/image-docs/{doc_id}/export")
async def export(doc_id: int, format: str = Query("png", pattern="^(png|tiff|svg|pdf|json)$"), scene: str | None = Query(None, pattern=ID), session: AsyncSession = Depends(get_session),
                 storage: LocalStorage = Depends(get_storage)):
    """내보내기. 제출처가 정해져 있고 연구 사진 · 그래프이면 부분 보정(영역 밝기 · 지우기 · 복제)이 든 그림은 내보내지 않는다."""
    doc = await _doc(session, doc_id)
    project = await _project(session, doc.project_id)
    asset = await _asset(session, doc.project_id, doc.asset_id)
    venue = venue_of(project)
    spec = ImageEditSpec.model_validate(doc.spec).model_dump()
    partial = render.partial_ops(spec)
    if venue and partial and spec["content"] in LOCKED_CONTENT and format != "json":
        raise api_error(422, "image_partial_locked", venue=venue, count=len(partial), content=spec["content"])
    path = storage.original_path(asset.sha256)
    one = next((s for s in spec["scenes"] if s["id"] == scene), None) if scene else None
    if scene and (one is None or format == "json"):
        raise api_error(404, "image_scene_not_found")
    if one:  # 장면 하나만: 그 장면의 요소만 남기고 장면 자리만큼 자른다
        spec["layers"] = [layer for layer in spec["layers"] if layer["scene"] == scene]
    area = (round(one["x"]), round(one["y"]), max(1, round(one["w"])), max(1, round(one["h"]))) if one else None
    try:
        if format == "json":
            body = json.dumps(await asyncio.to_thread(render.record, path, {"filename": asset.filename, "sha256": asset.sha256}, spec, venue),
                              ensure_ascii=False, indent=2).encode()
        else:
            body = await asyncio.to_thread(render.export, path, spec, format, lambda sha: layer_image(storage, sha), area)
    except pixels.OpError as exc:
        raise api_error(422, "image_op_outside", index=exc.index + 1, kind=exc.kind) from None
    except render.ScaleBarError:
        raise api_error(422, "image_scale_bar_needs_calibration") from None
    except render.LayerImageError:
        raise api_error(422, "layer_image_not_found") from None
    except render.InsetError:
        raise api_error(422, "image_inset_outside") from None
    stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in doc.name)[:60] or "image"
    stem += f"_{scene}" if scene else ""
    suffix = "_edit_record.json" if format == "json" else f".{format}"
    return Response(body, media_type=render.MEDIA[format], headers={"Content-Disposition": f'attachment; filename="{stem}{suffix}"'})
