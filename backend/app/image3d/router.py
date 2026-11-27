"""이미지 → 3D 표면 API: 그림 하나를 높이 지도 또는 윤곽 세우기로 VTP 표면 데이터로 만들어 프로젝트에 넣는다(무료, 이 컴퓨터)."""

import asyncio
import hashlib
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.datasets.router import _register
from app.deps import get_runner, get_session, get_settings, get_storage
from app.errors import api_error
from app.image3d import service as img3d
from app.jobs.runner import JobRunner
from app.projects.models import Project
from app.storage.local import LocalStorage

router = APIRouter(tags=["image3d"])
MAX_IMAGE = 20 * 1024 * 1024


@router.post("/projects/{project_id}/image3d", status_code=202)
async def image_to_surface(
    project_id: int,
    file: UploadFile = File(...),
    mode: Literal["height", "outline"] = Form("height"),
    width_nm: float = Form(..., gt=0, le=1e9),
    height_min_nm: float = Form(0.0, ge=-1e9, le=1e9),
    height_max_nm: float = Form(10.0, ge=-1e9, le=1e9),
    invert: bool = Form(False),
    threshold: float = Form(0.5, ge=0.0, le=1.0),
    thickness_nm: float = Form(10.0, ge=0, le=1e9),
    smooth_px: float = Form(0.0, ge=0, le=20),
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    data = await file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise api_error(413, "file_too_large", max_mb=MAX_IMAGE // (1024 * 1024))

    def build() -> bytes:
        gray = img3d.grid_from_image(data, smooth_px=smooth_px)
        z = img3d.heights(gray, mode=mode, invert=invert, height_min=height_min_nm, height_max=height_max_nm, threshold=threshold, thickness=thickness_nm)
        return img3d.surface_vtp(z, width_nm)

    try:
        vtp = await asyncio.to_thread(build)
    except img3d.ImageError as exc:
        raise api_error(422, exc.code, **exc.params) from exc
    sha256, size = storage.save_bytes(vtp)
    name = (file.filename or "image").rsplit(".", 1)[0][:80]
    event = ("image_surface", {"mode": mode, "image": file.filename or "image", "image_sha256": hashlib.sha256(data).hexdigest(),
                               "width_nm": width_nm, "height_min_nm": height_min_nm, "height_max_nm": height_max_nm, "invert": invert,
                               "threshold": threshold, "thickness_nm": thickness_nm, "smooth_px": smooth_px})
    registered = await _register(session, runner, storage, settings, project, f"{name}_{mode}.vtp", sha256, size, event)
    return {"dataset": {"id": registered["dataset"].id, "filename": registered["dataset"].filename}}
