"""Claude 작업 API: 견적(비용 작업) · 실행(제출처 규정 + 비용 승인 + 실제 토큰 기록)."""

import hashlib
import io
import json

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import edit_patch, from_text, tasks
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
from app.publication import ai_lock
from app.publication import rules as publication_rules

router = APIRouter(tags=["ai"])
# 승인 창에 보이는 작업 이름(공급자 이름은 따로 나옴)
TITLES = {"edit_by_words": "AI edit by words", "text_to_chart": "AI text to chart", "text_to_schematic": "AI text to schematic",
          "text_to_scene": "AI text to 3D scene"}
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
    if task == "edit_by_words":
        _check_edit(data)
    if task in tasks.FROM_TEXT:
        _check_from_text(task, data, pdf)
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode() + (pdf or b"") + b"".join(d for d, _ in images)).hexdigest()
    return data, pdf, images, digest


def _check_edit(data: dict) -> None:
    """말로 고치기 입력: 대상 · 문장 · 지금 문서(원래 검사를 통과해야 함) · 보낼 글 크기."""
    instruction = data.get("instruction")
    if data.get("target") not in edit_patch.TARGETS or not isinstance(instruction, str) or not 0 < len(instruction.strip()) <= 1000             or not isinstance(data.get("doc"), dict):
        raise api_error(422, "ai_payload_invalid")
    try:
        edit_patch.apply(data["target"], data["doc"], [])
        tasks.text("edit_by_words", data)
    except tasks.PayloadTooLarge as exc:
        raise api_error(422, "ai_edit_too_large") from exc
    except ValueError as exc:
        raise api_error(422, "ai_payload_invalid") from exc


# 그림 · 장면 · 그래프를 만들거나 고치는 작업: 제출처를 고르면 잠금(12/11 사용자 결정: 제출처 → AI · 부분 보정 잠금)
LOCKED_BY_VENUE = {"edit_by_words", *tasks.FROM_TEXT}


def _check_from_text(task: str, data: dict, pdf: bytes | None) -> None:
    """글로 만들기 입력: 글(또는 PDF) · 지시 · 지금 문서(모식도 · 장면). 글이 너무 길면 거절."""
    text, instruction = data.get("text") or "", data.get("instruction") or ""
    if not isinstance(text, str) or not isinstance(instruction, str) or len(instruction) > 1000:
        raise api_error(422, "ai_payload_invalid")
    if len(text) > from_text.MAX_SOURCE_TEXT:
        raise api_error(422, "ai_text_too_large", limit=from_text.MAX_SOURCE_TEXT)
    if task == "text_to_schematic":
        if not 0 < len(text.strip()) <= 4000 or pdf is not None:
            raise api_error(422, "ai_payload_invalid")
    elif not text.strip() and pdf is None:
        raise api_error(422, "ai_needs_text")
    try:
        if task != "text_to_chart":
            if not isinstance(data.get("doc"), dict):
                raise ValueError("doc")
            edit_patch.apply("image" if task == "text_to_schematic" else "scene", data["doc"], [])
        tasks.text(task, data)
    except tasks.PayloadTooLarge as exc:
        raise api_error(422, "ai_edit_too_large") from exc
    except ValueError as exc:
        raise api_error(422, "ai_payload_invalid") from exc


def _from_text_result(task: str, data: dict, pdf: bytes | None, result: dict) -> dict:
    """AI 답 → 원문 대조 · 사양 적용(제안). 숫자는 원문에서 확인된 것만 쓰게 화면이 거른다."""
    pages = from_text.source_pages(quotes.page_texts(pdf) if pdf else None, data.get("text"))
    if task == "text_to_chart":
        return from_text.check_chart(result, pages)
    patch = [p for p in result.get("patch") or [] if isinstance(p, dict)]
    target = "image" if task == "text_to_schematic" else "scene"
    out = {"reply": str(result.get("reply") or "")[:1000], **edit_patch.apply(target, data["doc"], patch, data.get("context"))}
    if task == "text_to_scene":
        out["sources"] = from_text.check_sources(result.get("sources") or [], pages, out["proposed"])
    return out


def _venue_lock(task: str, project) -> None:
    if task in LOCKED_BY_VENUE:
        ai_lock.require_unlocked(project)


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
    _venue_lock(task, await _project(session, project_id))
    data, pdf, images, digest = await _inputs(task, project_id, payload, file, image, settings)
    provider, model = llm_provider.current(settings.paper_model)
    exact = True
    try:
        client = _client(request, provider)
        if provider == "google":
            texts = quotes.page_texts(pdf) if pdf else []
            input_tokens, exact = await google_text.count(client, model, tasks.SYSTEM[task], pdf, images, tasks.text(task, data),
                                                          len(texts), pdf_chars=sum(len(t) for t in texts), schema=tasks.SCHEMAS.get(task))
        else:
            input_tokens = await tasks.count(client, model, task, tasks.messages(task, payload=data, pdf=pdf, images=images))
    except Exception as exc:  # noqa: BLE001
        raise _ai_error(exc) from exc
    item = {"service": "llm_api", "provider": provider, "model": model, "input_tokens": input_tokens,
            "output_tokens": tasks.MAX_OUTPUT[task], "output_is_upper_bound": provider == "anthropic" and exact}
    extra = {"task": task, "inputs": digest, "provider": provider, "model": model}
    try:
        job, checks = await cs.estimate(session, project_id=project_id, kind=f"claude_{task}", title=TITLES.get(task, f"AI {task}"), items=[item],
                                        idempotency_key=f"claude:{project_id}:{task}:{digest[:40]}", extra=extra, minutes=2.0)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    return {"input_tokens": input_tokens, "cost_job": await cs.job_out(session, job, checks)}


@router.post("/projects/{project_id}/ai/{task}/run")
async def run(project_id: int, task: str, request: Request, payload: str = Form("{}"), cost_job_id: int | None = Form(None),
              file: UploadFile | None = File(None), image: UploadFile | None = File(None),
              session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    project = await _project(session, project_id)
    _venue_lock(task, project)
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
            text, usage = await google_text.generate(client, model, tasks.SYSTEM[task], pdf, images, tasks.text(task, data),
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
    if task in tasks.FROM_TEXT:
        result = _from_text_result(task, data, pdf, result)
    if task == "edit_by_words":
        patch = result.get("patch") if isinstance(result.get("patch"), list) else []
        result.update(edit_patch.apply(data["target"], data["doc"], [p for p in patch if isinstance(p, dict)], data.get("context")))
    result["cost_job"] = await cs.job_out(session, job)
    return result
