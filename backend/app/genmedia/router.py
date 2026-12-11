"""AI 영상 · 이미지 API(Gemini): 상태 · 견적(비용 작업) · 만들기(제출처 규정 + 비용 승인) · 목록 · 받기 · 지우기."""

import asyncio
import os
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.costs import service as cs
from app.deps import get_session, get_settings
from app.errors import api_error
from app.genmedia import service as gm
from app.projects.models import Project
from app.projects.scene import Scene
from app.publication import ai_lock
from app.publication import rules as publication_rules

router = APIRouter(tags=["genmedia"])
FEATURE = {"video": "ai_video", "image": "ai_illustration"}
API_VERSION = "v1beta"


class MediaIn(BaseModel):
    kind: Literal["video", "image"]
    prompt: str = Field(min_length=3, max_length=2000)
    seconds: int = Field(6, ge=3, le=15)
    resolution: Literal["360p", "720p", "1080p", "4k"] = "720p"
    aspect: Literal["16:9", "9:16", "1:1"] = "16:9"
    size: Literal["0.5K", "1K", "2K", "4K"] = "2K"
    cost_job_id: int | None = None

    def params(self) -> dict:
        base = {"prompt": self.prompt, "aspect": self.aspect}
        return {**base, "seconds": self.seconds, "resolution": self.resolution} if self.kind == "video" else {**base, "size": self.size}


def key_configured() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def _client(request: Request):
    injected = getattr(request.app.state, "genmedia_client", None)
    if injected is not None:
        return injected
    if not key_configured():
        raise api_error(400, "genmedia_key_missing")
    from google import genai

    # Omni 영상(gemini-omni-1.2-flash)은 v1beta 주소에만 있다(2026-11-27 모델 목록으로 확인, 기본 v1 에는 preview 만)
    return genai.Client(http_options={"api_version": API_VERSION})


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


def _folder(settings: Settings, project_id: int):
    return settings.storage_dir / "ai_media" / str(project_id)


def _cost(body: MediaIn) -> dict:
    return gm.video_cost(body.seconds, body.resolution, body.prompt) if body.kind == "video" else gm.image_cost(body.size, body.prompt)


@router.get("/genmedia/status")
async def status():
    return {"key_configured": key_configured(), "video_model": gm.VIDEO_MODEL, "image_model": gm.IMAGE_MODEL, "source": gm.SOURCE,
            "video_tokens_per_second": gm.VIDEO_TOKENS_PER_SECOND, "video_output_per_m": gm.VIDEO_OUTPUT_PER_M, "image_price": gm.IMAGE_PRICE,
            "upscale": None, "notes": ["Veo and Imagen are shut down in the Gemini API", "No upscale function in the Gemini API"]}


@router.post("/projects/{project_id}/genmedia/estimate")
async def estimate(project_id: int, body: MediaIn, session: AsyncSession = Depends(get_session)):
    """견적 → 비용 작업(승인 대기). 제출처를 골랐으면 잠금(SynthID 워터마크가 든 결과를 만들지 않음)."""
    project = await _project(session, project_id)
    ai_lock.require_unlocked(project)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    state = publication_rules.feature_state(publication, FEATURE[body.kind])
    cost = _cost(body)
    params = body.params()
    extra = gm.spec_extra(body.kind, params)
    model = gm.VIDEO_MODEL if body.kind == "video" else gm.IMAGE_MODEL
    item = {"service": "video_api" if body.kind == "video" else "image_api", "amount_usd": cost["usd"], "name": model, "source": gm.SOURCE}
    import hashlib
    import json

    key = f"genmedia:{project_id}:{hashlib.sha256(json.dumps(extra, sort_keys=True).encode()).hexdigest()[:32]}"
    try:
        job, checks = await cs.estimate(session, project_id=project_id, kind=f"ai_{body.kind}", title=f"AI {body.kind}: {body.prompt[:60]}",
                                        items=[item], idempotency_key=key, extra=extra, minutes=2.0 if body.kind == "video" else 0.5)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    return {"cost": cost, "model": model, "publication": state, "cost_job": await cs.job_out(session, job, checks)}


@router.post("/projects/{project_id}/genmedia/generate")
async def generate(project_id: int, body: MediaIn, request: Request, session: AsyncSession = Depends(get_session),
                   settings: Settings = Depends(get_settings)):
    """제출처 잠금 · 규정 확인 → 비용 승인 확인(같은 사양, 한 번만) → 생성 → 저장 → 실제 비용 기록."""
    project = await _project(session, project_id)
    ai_lock.require_unlocked(project)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE[body.kind])
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE[body.kind], level=exc.state["level"], state=exc.state["state"]) from exc
    params = body.params()
    try:
        job = await cs.require_approved(session, body.cost_job_id, project_id=project_id, kind=f"ai_{body.kind}", extra=gm.spec_extra(body.kind, params))
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    client = _client(request)
    try:
        if body.kind == "video":
            data, usage = await asyncio.to_thread(gm.generate_video, client, body.prompt, body.seconds, body.resolution, "16:9" if body.aspect == "1:1" else body.aspect)
        else:
            data, usage = await asyncio.to_thread(gm.generate_image, client, body.prompt, body.size, body.aspect)
    except Exception as exc:  # noqa: BLE001 — 실패한 요청은 보통 청구되지 않음(공급자 화면에서 확인)
        await cs.finish(session, job, "failed")
        raise api_error(502, "genmedia_failed", message=str(exc)[:300]) from exc
    cost = _cost(body)
    amount = cost["usd"]
    if usage.get("output_tokens") and body.kind == "video":
        amount = usage["output_tokens"] / 1e6 * gm.VIDEO_OUTPUT_PER_M + usage.get("input_tokens", cost["input_tokens"]) / 1e6 * gm.VIDEO_INPUT_PER_M
    model = gm.VIDEO_MODEL if body.kind == "video" else gm.IMAGE_MODEL
    await cs.record(session, job, service="video_api" if body.kind == "video" else "image_api", provider="google", model=model, amount_usd=amount,
                    input_tokens=int(usage.get("input_tokens", 0)), output_tokens=int(usage.get("output_tokens", 0)),
                    note="from API usage" if usage else "official per-second/per-image formula")
    await cs.finish(session, job, "completed")
    info = gm.store(_folder(settings, project_id), body.kind, data,
                    {"prompt": body.prompt, "model": model, **params, "cost_usd": round(amount, 4), "cost_job_id": job.id,
                     "disclosure": publication_rules.disclosures(publication, [FEATURE[body.kind]])})
    return info


@router.get("/projects/{project_id}/genmedia")
async def listing(project_id: int, settings: Settings = Depends(get_settings)):
    return gm.listing(_folder(settings, project_id))


@router.get("/projects/{project_id}/genmedia/{media_id}/file")
async def media_file(project_id: int, media_id: str, settings: Settings = Depends(get_settings)):
    folder = _folder(settings, project_id)
    for path in folder.glob(f"{media_id}.*"):
        if path.suffix in (".mp4", ".png") and path.parent == folder:
            return FileResponse(path, media_type="video/mp4" if path.suffix == ".mp4" else "image/png", filename=path.name)
    raise api_error(404, "genmedia_not_found")


@router.delete("/projects/{project_id}/genmedia/{media_id}", status_code=204)
async def media_delete(project_id: int, media_id: str, settings: Settings = Depends(get_settings)):
    folder = _folder(settings, project_id)
    found = False
    for path in folder.glob(f"{media_id}.*"):
        if path.parent == folder:
            path.unlink()
            found = True
    if not found:
        raise api_error(404, "genmedia_not_found")
