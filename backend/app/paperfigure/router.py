"""읽은 논문 → 편집할 수 있는 그림. AI 를 부르지 않으므로 돈이 들지 않는다."""

import asyncio

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.deps import get_session, get_settings, get_storage
from app.errors import api_error
from app.figures.models import FigureAsset
from app.imageedit.models import ImageDoc
from app.imageedit.schemas import ImageDocOut, ImageEditSpec, SceneArt
from app.paperfigure import store
from app.projects.models import Project
from app.storage.local import LocalStorage

router = APIRouter(tags=["paper-figure"])


class FigureIn(BaseModel):
    project_id: int = Field(ge=1)


async def _drawn(work, settings: Settings, sha256: str, read_id: str, *rest):
    try:
        out = await asyncio.to_thread(work, settings.storage_dir, sha256, read_id, *rest)
    except store.CannotDraw:
        raise api_error(422, "scene_art_impossible") from None
    except store.NothingToDraw:
        raise api_error(422, "paper_figure_empty") from None
    except ValueError:
        out = None
    if out is None:
        raise api_error(404, "paper_read_not_found")
    return out


@router.get("/papers/library/{sha256}/reads/{read_id}/figure.png")
async def preview(sha256: str, read_id: str, settings: Settings = Depends(get_settings)):
    """읽은 내용으로 그린 그림의 미리 보기(처음 한 번은 몇 초 걸린다)."""
    return Response(await _drawn(store.preview, settings, sha256, read_id), media_type="image/png", headers={"Cache-Control": "no-cache"})


@router.get("/papers/library/{sha256}/reads/{read_id}/scene-choices")
async def choices(sha256: str, read_id: str, settings: Settings = Depends(get_settings)) -> dict:
    """장면 그림을 고칠 때 고를 수 있는 모양 · 금속 · 기구 · 부품 · 값."""
    return await _drawn(store.choices, settings, sha256, read_id)


@router.post("/papers/library/{sha256}/reads/{read_id}/scene-art")
async def scene_art(sha256: str, read_id: str, body: SceneArt, settings: Settings = Depends(get_settings)) -> dict:
    """장면 하나의 그림만 바꾼 값으로 다시 그린다(요소들과 화살표가 붙는 윤곽 번호)."""
    return await _drawn(store.scene_art, settings, sha256, read_id, body.model_dump())


@router.post("/papers/library/{sha256}/reads/{read_id}/figure", status_code=201, response_model=ImageDocOut)
async def create(sha256: str, read_id: str, body: FigureIn, session: AsyncSession = Depends(get_session),
                 settings: Settings = Depends(get_settings), storage: LocalStorage = Depends(get_storage)):
    """읽은 내용으로 그린 그림을 프로젝트에 편집 문서로 만든다."""
    if await session.get(Project, body.project_id) is None:
        raise api_error(404, "project_not_found")
    drawn = await _drawn(store.figure, settings, sha256, read_id)
    spec = ImageEditSpec.model_validate({"content": "illustration", "layers": drawn["layers"], "links": drawn["links"], "scenes": drawn["scenes"],
                                         "paper": {"sha256": sha256, "read_id": read_id}}).model_dump()
    png = await asyncio.to_thread(store.white, drawn["width"], drawn["height"])
    base, size = await asyncio.to_thread(storage.save_bytes, png)
    name = drawn["title"][:120]
    asset = FigureAsset(project_id=body.project_id, filename=f"{name[:100]}.png", sha256=base, size=size, width=drawn["width"], height=drawn["height"])
    session.add(asset)
    await session.flush()
    doc = ImageDoc(project_id=body.project_id, asset_id=asset.id, name=name, spec=spec)
    session.add(doc)
    await session.commit()
    return doc
