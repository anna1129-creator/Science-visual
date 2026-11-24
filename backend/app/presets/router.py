from fastapi import APIRouter, Body, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_session
from app.errors import api_error
from app.presets.models import Preset
from app.presets.schemas import PresetIn, PresetOut

router = APIRouter(prefix="/presets", tags=["presets"])
MAX_PRESETS = 500


@router.get("", response_model=list[PresetOut])
async def list_presets(
    kind: str | None = Query(None, pattern=r"^(display|style|graph)$"), session: AsyncSession = Depends(get_session)
):
    """내 프리셋(이름 순)."""
    query = select(Preset).order_by(Preset.name, Preset.id)
    if kind:
        query = query.where(Preset.kind == kind)
    return list(await session.scalars(query))


@router.post("", status_code=201, response_model=PresetOut)
async def save_preset(body: PresetIn = Body(...), session: AsyncSession = Depends(get_session)):
    """프리셋 저장. 내용은 종류별로 검사한다."""
    count = len(list(await session.scalars(select(Preset.id))))
    if count >= MAX_PRESETS:
        raise api_error(409, "preset_limit", limit=MAX_PRESETS)
    preset = Preset(kind=body.kind, name=body.name, data=body.data.model_dump())
    session.add(preset)
    await session.commit()
    return preset


@router.delete("/{preset_id}", status_code=204)
async def delete_preset(preset_id: int, session: AsyncSession = Depends(get_session)):
    """프리셋 지우기."""
    preset = await session.get(Preset, preset_id)
    if preset is None:
        raise api_error(404, "preset_not_found")
    await session.delete(preset)
    await session.commit()
    return Response(status_code=204)
