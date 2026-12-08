"""Claude 작업 API: 견적(비용 작업) · 실행(제출처 규정 + 비용 승인 + 실제 토큰 기록)."""

import hashlib
import io
import json

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import tasks
from app.config import Settings
from app.costs import service as cs
from app.deps import get_session, get_settings
from app.errors import api_error
from app.final import service as final
from app.llm import google_text
from app.llm import provider as llm_provider
from app.papers import quotes
from app.papers.router import FEATURE, _ai_error, _charge, _client, _pdf, _project
from app.projects.scene import Scene
from app.publication import rules as publication_rules

router = APIRouter(tags=["ai"])
MAX_IMAGE = 8 * 1024 * 1024


async def _inputs(task: str, project_id: int, payload: str, file: UploadFile | None, image: UploadFile | None, settings: Settings):
    if task not in tasks.TASKS:
        raise api_error(404, "ai_task_unknown", task=task)
    try:
        data = json.loads(payload or "{}")
    except ValueError as exc:
        raise api_error(422, "ai_payload_invalid") from exc
    pdf = await _pdf(file) if file is not None else None
    images: list[tuple[bytes, str]] = []
    if image is not None:
        raw = await image.read()
        if len(raw) > MAX_IMAGE or image.content_type not in ("image/png", "image/jpeg"):
            raise api_error(422, "ai_image_invalid")
        images.append((raw, image.content_type))
    if task == "quality_review":
        images = _final_frames(settings, project_id)
        if not images:
            raise api_error(409, "ai_no_frames")
    if task in ("summary", "accuracy_check", "sim_conditions") and pdf is None:
        raise api_error(422, "ai_needs_pdf")
    if task == "figure_analysis" and not images:
        raise api_error(422, "ai_needs_image")
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode() + (pdf or b"") + b"".join(d for d, _ in images)).hexdigest()
    return data, pdf, images, digest


def _final_frames(settings: Settings, project_id: int, count: int = 6) -> list[tuple[bytes, str]]:
    """최종 영상 프레임에서 고르게 6장(가로 1280 이하 JPEG 로 줄여 토큰을 아낌)."""
    from PIL import Image

    frames = sorted((final.folder(settings.storage_dir, project_id) / "frames").glob("frame_*.*"))
    if not frames:
        return []
    picks = [frames[round(i * (len(frames) - 1) / max(count - 1, 1))] for i in range(min(count, len(frames)))]
    out = []
    for path in picks:
        img = Image.open(path).convert("RGB")
        img.thumbnail((1280, 1280))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        out.append((buf.getvalue(), "image/jpeg"))
    return out


@router.post("/projects/{project_id}/ai/{task}/estimate")
async def estimate(project_id: int, task: str, request: Request, payload: str = Form("{}"), file: UploadFile | None = File(None),
                   image: UploadFile | None = File(None), session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    await _project(session, project_id)
    data, pdf, images, digest = await _inputs(task, project_id, payload, file, image, settings)
    provider, model = llm_provider.current(settings.paper_model)
    exact = True
    try:
        client = _client(request, provider)
        if provider == "google":
            texts = quotes.page_texts(pdf) if pdf else []
            input_tokens, exact = await google_text.count(client, model, tasks.SYSTEM[task], pdf, images, json.dumps(data, ensure_ascii=False),
                                                          len(texts), pdf_chars=sum(len(t) for t in texts), schema=tasks.SCHEMAS.get(task))
        else:
            input_tokens = await tasks.count(client, model, task, tasks.messages(task, payload=data, pdf=pdf, images=images))
    except Exception as exc:  # noqa: BLE001
        raise _ai_error(exc) from exc
    item = {"service": "llm_api", "provider": provider, "model": model, "input_tokens": input_tokens,
            "output_tokens": tasks.MAX_OUTPUT[task], "output_is_upper_bound": provider == "anthropic" and exact}
    extra = {"task": task, "inputs": digest, "provider": provider, "model": model}
    try:
        job, checks = await cs.estimate(session, project_id=project_id, kind=f"claude_{task}", title=f"Claude {task}", items=[item],
                                        idempotency_key=f"claude:{project_id}:{task}:{digest[:40]}", extra=extra, minutes=2.0)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    return {"input_tokens": input_tokens, "cost_job": await cs.job_out(session, job, checks)}


@router.post("/projects/{project_id}/ai/{task}/run")
async def run(project_id: int, task: str, request: Request, payload: str = Form("{}"), cost_job_id: int | None = Form(None),
              file: UploadFile | None = File(None), image: UploadFile | None = File(None),
              session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    project = await _project(session, project_id)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE)
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE, level=exc.state["level"], state=exc.state["state"]) from exc
    data, pdf, images, digest = await _inputs(task, project_id, payload, file, image, settings)
    try:
        provider, model = llm_provider.current(settings.paper_model)
        job = await cs.require_approved(session, cost_job_id, project_id=project_id, kind=f"claude_{task}",
                                        extra={"task": task, "inputs": digest, "provider": provider, "model": model})
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    client = _client(request, provider)
    try:
        if provider == "google":
            text, usage = await google_text.generate(client, model, tasks.SYSTEM[task], pdf, images, json.dumps(data, ensure_ascii=False)[:20000],
                                                     tasks.SCHEMAS[task], tasks.MAX_OUTPUT[task])
            result = tasks.verify(google_text.parse(text), pdf)
        else:
            result, usage = await tasks.run(client, model, task, tasks.messages(task, payload=data, pdf=pdf, images=images), pdf)
    except Exception as exc:  # noqa: BLE001
        await cs.finish(session, job, "failed")
        raise _ai_error(exc) from exc
    await _charge(session, job, usage, model, note="refused" if result.get("refused") else "", provider=provider)
    await cs.finish(session, job, "failed" if result.get("refused") else "completed")
    if result.get("refused"):
        raise api_error(422, "paper_ai_refused", category=None)
    result["cost_job"] = await cs.job_out(session, job)
    return result
