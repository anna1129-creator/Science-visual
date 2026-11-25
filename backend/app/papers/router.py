"""논문 PDF 읽기(Claude API): 상태 · 견적 · 값 뽑기. PDF 는 저장하지 않는다."""

import os

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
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


@router.get("/papers/status")
async def status(settings: Settings = Depends(get_settings)):
    """키가 들어 있는지와 쓸 모델."""
    return {"key_configured": key_configured(), "model": settings.paper_model, "priced": settings.paper_model in paper_extract.PRICES}


@router.post("/projects/{project_id}/papers/estimate")
async def estimate(project_id: int, request: Request, file: UploadFile = File(...), focus: str = Form(""),
                   session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """보내기 전 견적(쪽 수 · 입력 토큰 · 최대 요금). 토큰 세기는 무료이고 PDF 는 Anthropic 에 한 번 보내진다."""
    await _project(session, project_id)
    pdf = await _pdf(file)
    try:
        return await paper_extract.estimate(_client(request), settings.paper_model, pdf, focus[:500])
    except Exception as exc:  # noqa: BLE001 — Anthropic 오류만 바꾸고 나머지는 다시 올림
        raise _ai_error(exc) from exc


@router.post("/projects/{project_id}/papers/extract")
async def extract(project_id: int, request: Request, file: UploadFile = File(...), focus: str = Form(""),
                  session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """PDF 를 Claude 에 보내 값 · 단계 제안을 받는다. 제출처 규정의 'AI 로 논문 읽기' 확인이 먼저 있어야 한다."""
    project = await _project(session, project_id)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE)
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE, level=exc.state["level"], state=exc.state["state"]) from exc
    pdf = await _pdf(file)
    client = _client(request)
    try:
        result = await paper_extract.extract(client, settings.paper_model, pdf, focus[:500])
    except paper_extract.Refused as exc:
        raise api_error(422, "paper_ai_refused", category=exc.args[0] if exc.args else None) from exc
    except Exception as exc:  # noqa: BLE001
        raise _ai_error(exc) from exc
    paper_extract.log_request(settings.storage_dir / "ai_requests.jsonl", project_id=project_id, filename=file.filename or "paper.pdf",
                              pdf=pdf, result=result)
    result["disclosure"] = publication_rules.disclosures(publication, [FEATURE])
    return result
