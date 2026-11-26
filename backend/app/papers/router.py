"""논문 PDF 읽기(Claude API): 상태 · 견적 · 값 뽑기. PDF 는 저장하지 않는다."""

import os

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

import hashlib

from app.config import Settings
from app.costs import service as cs
from app.deps import get_session, get_settings
from app.errors import api_error
from app.papers import extract as paper_extract
from app.projects.models import Project
from app.projects.scene import Scene
from app.publication import rules as publication_rules

router = APIRouter(tags=["papers"])
MAX_PDF_BYTES = 32 * 1024 * 1024  # Claude API 요청 한도
FEATURE = "ai_text_assist"


def key_configured() -> bool:
    """API 키가 있는지(값은 읽지 않음)."""
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def _client(request: Request):
    """시험에서는 app.state.paper_client 를 쓰고, 아니면 환경변수의 키로 Anthropic 비동기 클라이언트."""
    injected = getattr(request.app.state, "paper_client", None)
    if injected is not None:
        return injected
    if not key_configured():
        raise api_error(400, "paper_ai_key_missing")
    import anthropic

    return anthropic.AsyncAnthropic()


async def _pdf(file: UploadFile) -> bytes:
    data = await file.read()
    if len(data) > MAX_PDF_BYTES:
        raise api_error(413, "paper_pdf_too_large", limit_mb=MAX_PDF_BYTES // (1024 * 1024))
    if not data.startswith(b"%PDF"):
        raise api_error(422, "paper_not_pdf")
    return data


async def _project(session: AsyncSession, project_id: int) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    return project


def _ai_error(exc: Exception):
    """Anthropic 오류 → 화면이 번역할 코드."""
    import anthropic

    if isinstance(exc, anthropic.AuthenticationError):
        return api_error(401, "paper_ai_key_invalid")
    if isinstance(exc, anthropic.PermissionDeniedError):
        return api_error(403, "paper_ai_permission")
    if isinstance(exc, anthropic.RateLimitError):
        return api_error(429, "paper_ai_rate_limited")
    if isinstance(exc, anthropic.BadRequestError):
        return api_error(400, "paper_ai_bad_request", message=str(getattr(exc, "message", exc))[:300])
    if isinstance(exc, anthropic.APIStatusError):
        return api_error(502, "paper_ai_server_error", status=exc.status_code)
    if isinstance(exc, anthropic.APIConnectionError):
        return api_error(502, "paper_ai_unreachable")
    raise exc


async def _charge(session: AsyncSession, job, usage: dict, approved_model: str, note: str = "") -> None:
    """실제 토큰으로 비용 기록(확정 전 추정 — 공급자 청구로 확정할 수 있음)."""
    model = usage.get("model") or approved_model
    settings = await cs.get_settings(session)
    try:
        price = cs.llm_price(settings, "anthropic", model)
    except cs.CostError:
        price = cs.llm_price(settings, "anthropic", approved_model)
        note = f"{note} price of {model} unknown, approved model price used".strip()
    tin, tout = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
    amount = tin / 1e6 * price["input"] + tout / 1e6 * price["output"]
    await cs.record(session, job, service="llm_api", provider="anthropic", model=model, amount_usd=amount, input_tokens=tin, output_tokens=tout,
                    note=note or "from API usage")


@router.get("/papers/status")
async def status(settings: Settings = Depends(get_settings)):
    """키가 들어 있는지와 쓸 모델."""
    return {"key_configured": key_configured(), "model": settings.paper_model, "priced": settings.paper_model in paper_extract.PRICES}


def _spec(project_id: int, pdf: bytes, model: str, focus: str) -> tuple[str, dict]:
    """이 요청의 사양(같은 PDF · 모델 · 찾을 것 · 프롬프트 판) → 멱등 키와 승인 대상."""
    digest = hashlib.sha256(pdf).hexdigest()
    extra = {"sha256": digest, "model": model, "focus": focus, "prompt": paper_extract.PROMPT_VERSION}
    key = f"paper_read:{project_id}:{digest[:20]}:{hashlib.sha256(repr(sorted(extra.items())).encode()).hexdigest()[:20]}"
    return key, extra


@router.post("/projects/{project_id}/papers/estimate")
async def estimate(project_id: int, request: Request, file: UploadFile = File(...), focus: str = Form(""),
                   session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """보내기 전 견적: 입력 토큰은 count_tokens(무료)로 정확히, 출력은 상한. 비용 작업(승인 대기)을 함께 만든다."""
    await _project(session, project_id)
    pdf = await _pdf(file)
    focus = focus[:500]
    try:
        found = await paper_extract.estimate(_client(request), settings.paper_model, pdf, focus)
    except Exception as exc:  # noqa: BLE001 — Anthropic 오류만 바꾸고 나머지는 다시 올림
        raise _ai_error(exc) from exc
    key, extra = _spec(project_id, pdf, settings.paper_model, focus)
    item = {"service": "llm_api", "provider": "anthropic", "model": settings.paper_model, "input_tokens": found["input_tokens"],
            "output_tokens": paper_extract.MAX_OUTPUT_TOKENS, "output_is_upper_bound": True}
    try:
        job, state = await cs.estimate(session, project_id=project_id, kind="paper_read", title=f"Paper read: {file.filename or 'paper.pdf'}"[:200],
                                       items=[item], idempotency_key=key, extra=extra, minutes=3.0)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    return {**found, "cost_job": await cs.job_out(session, job, state)}


@router.post("/projects/{project_id}/papers/extract")
async def extract(project_id: int, request: Request, file: UploadFile = File(...), focus: str = Form(""), cost_job_id: int | None = Form(None),
                  session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """PDF 를 Claude 에 보내 값 · 단계 제안을 받는다. 제출처 규정 확인과 비용 승인(cost_job_id)이 먼저 있어야 한다."""
    project = await _project(session, project_id)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE)
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE, level=exc.state["level"], state=exc.state["state"]) from exc
    pdf = await _pdf(file)
    focus = focus[:500]
    client = _client(request)
    _, extra = _spec(project_id, pdf, settings.paper_model, focus)
    try:
        job = await cs.require_approved(session, cost_job_id, project_id=project_id, kind="paper_read", extra=extra)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    try:
        result = await paper_extract.extract(client, settings.paper_model, pdf, focus)
    except paper_extract.Refused as exc:
        usage = exc.args[1] if len(exc.args) > 1 else {}
        await _charge(session, job, usage, settings.paper_model, note="refused")
        await cs.finish(session, job, "failed")
        raise api_error(422, "paper_ai_refused", category=exc.args[0] if exc.args else None) from exc
    except Exception as exc:  # noqa: BLE001 — 오류 응답은 보통 청구되지 않음(공급자 청구 화면에서 확인)
        await cs.finish(session, job, "failed")
        raise _ai_error(exc) from exc
    await _charge(session, job, {"input_tokens": result["usage"]["input_tokens"], "output_tokens": result["usage"]["output_tokens"],
                                 "model": result.get("model")}, settings.paper_model)
    await cs.finish(session, job, "completed")
    result["cost_job"] = await cs.job_out(session, job)
    paper_extract.log_request(settings.storage_dir / "ai_requests.jsonl", project_id=project_id, filename=file.filename or "paper.pdf",
                              pdf=pdf, result=result)
    result["disclosure"] = publication_rules.disclosures(publication, [FEATURE])
    return result
