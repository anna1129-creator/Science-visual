"""논문 PDF 읽기(Claude API): 상태 · 견적 · 값 뽑기. 읽은 PDF 는 이 컴퓨터의 보관함에 함께 둔다(실린 그림 열기 · 다시 읽기)."""

import asyncio
import hashlib

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.costs import service as cs
from app.deps import get_session, get_settings, get_storage
from app.errors import api_error
from app.llm import provider as llm_provider
from app.papers import extract as paper_extract
from app.papers import library
from app.projects.models import Project
from app.projects.scene import Scene
from app.publication import rules as publication_rules
from app.storage.local import LocalStorage

router = APIRouter(tags=["papers"])
MAX_PDF_BYTES = 32 * 1024 * 1024  # Claude API 요청 한도
FEATURE = "ai_text_assist"


def key_configured() -> bool:
    """지금 고른 공급자의 API 키가 있는지(값은 읽지 않음)."""
    return llm_provider.key_configured(llm_provider.current("")[0])


def _client(request: Request, provider: str = "anthropic"):
    """시험에서는 app.state.paper_client(Claude) · google_text_client(Gemini), 아니면 환경변수 키로 만든 클라이언트."""
    injected = getattr(request.app.state, "paper_client" if provider == "anthropic" else "google_text_client", None)
    if injected is not None:
        return injected
    if not llm_provider.key_configured(provider):
        raise api_error(400, "paper_ai_key_missing" if provider == "anthropic" else "genmedia_key_missing")
    if provider == "google":
        from google import genai

        return genai.Client()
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
    """Anthropic · Gemini 오류 → 화면이 번역할 코드."""
    import anthropic
    from google.genai import errors as gerrors

    if isinstance(exc, gerrors.APIError):
        code = int(getattr(exc, "code", 0) or 0)
        if code in (401, 403) or "API key" in str(exc):
            return api_error(401, "paper_ai_key_invalid")
        if code == 429:
            return api_error(429, "paper_ai_rate_limited")
        if 400 <= code < 500:
            return api_error(400, "paper_ai_bad_request", message=str(getattr(exc, "message", exc))[:300])
        return api_error(502, "paper_ai_server_error", status=code)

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


async def _charge(session: AsyncSession, job, usage: dict, approved_model: str, note: str = "", provider: str = "anthropic") -> None:
    """실제 토큰으로 비용 기록(확정 전 추정 — 공급자 청구로 확정할 수 있음)."""
    model = usage.get("model") or approved_model
    settings = await cs.get_settings(session)
    try:
        price = cs.llm_price(settings, provider, model)
    except cs.CostError:
        price = cs.llm_price(settings, provider, approved_model)
        note = f"{note} price of {model} unknown, approved model price used".strip()
    tin, tout = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
    amount = tin / 1e6 * price["input"] + tout / 1e6 * price["output"]
    await cs.record(session, job, service="llm_api", provider=provider, model=model, amount_usd=amount, input_tokens=tin, output_tokens=tout,
                    note=note or "from API usage")


@router.get("/papers/status")
async def status(settings: Settings = Depends(get_settings)):
    """키가 들어 있는지와 쓸 모델."""
    provider, model = llm_provider.current(settings.paper_model)
    return {"key_configured": llm_provider.key_configured(provider), "provider": provider, "model": model,
            "priced": f"{provider}/{model}" in cs.BUILTIN_LLM_PRICES}


def _spec(project_id: int, pdf: bytes, model: str, focus: str, provider: str = "anthropic") -> tuple[str, dict]:
    """이 요청의 사양(같은 PDF · 공급자 · 모델 · 찾을 것 · 프롬프트 판) → 멱등 키와 승인 대상."""
    digest = hashlib.sha256(pdf).hexdigest()
    extra = {"sha256": digest, "provider": provider, "model": model, "focus": focus, "prompt": paper_extract.PROMPT_VERSION}
    key = f"paper_read:{project_id}:{digest[:20]}:{hashlib.sha256(repr(sorted(extra.items())).encode()).hexdigest()[:20]}"
    return key, extra


@router.post("/projects/{project_id}/papers/estimate")
async def estimate(project_id: int, request: Request, file: UploadFile = File(...), focus: str = Form(""),
                   session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """보내기 전 견적: 입력 토큰은 count_tokens(무료)로 정확히, 출력은 상한. 비용 작업(승인 대기)을 함께 만든다."""
    await _project(session, project_id)
    pdf = await _pdf(file)
    focus = focus[:500]
    provider, model = llm_provider.current(settings.paper_model)
    try:
        client = _client(request, provider)
        found = await (paper_extract.estimate_google(client, model, pdf, focus) if provider == "google"
                       else paper_extract.estimate(client, model, pdf, focus))
    except Exception as exc:  # noqa: BLE001 — 공급자 오류만 바꾸고 나머지는 다시 올림
        raise _ai_error(exc) from exc
    key, extra = _spec(project_id, pdf, model, focus, provider)
    # Claude 는 max_tokens 가 출력 상한(생각 포함)이라 최댓값, Gemini 는 생각 토큰이 따로 셀 수 있어 상한이 아님 → 여유를 붙임
    item = {"service": "llm_api", "provider": provider, "model": model, "input_tokens": found["input_tokens"],
            "output_tokens": paper_extract.MAX_OUTPUT_TOKENS, "output_is_upper_bound": provider == "anthropic" and found.get("input_exact", True)}
    try:
        job, state = await cs.estimate(session, project_id=project_id, kind="paper_read", title=f"Paper read: {file.filename or 'paper.pdf'}"[:200],
                                       items=[item], idempotency_key=key, extra=extra, minutes=3.0)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    previous = library.latest_read(settings.storage_dir, hashlib.sha256(pdf).hexdigest(), "structure")
    # 이미 읽은 논문이면 알려 준다(보관함의 결과를 무료로 다시 쓸 수 있게)
    return {**found, "cost_job": await cs.job_out(session, job, state), "previous_read": previous,
            "sha256": hashlib.sha256(pdf).hexdigest()}


@router.post("/projects/{project_id}/papers/extract")
async def extract(project_id: int, request: Request, file: UploadFile = File(...), focus: str = Form(""), cost_job_id: int | None = Form(None),
                  session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings), storage: LocalStorage = Depends(get_storage)):
    """PDF 를 Claude 에 보내 값 · 단계 제안을 받는다. 제출처 규정 확인과 비용 승인(cost_job_id)이 먼저 있어야 한다."""
    project = await _project(session, project_id)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE)
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE, level=exc.state["level"], state=exc.state["state"]) from exc
    pdf = await _pdf(file)
    focus = focus[:500]
    provider, model = llm_provider.current(settings.paper_model)
    client = _client(request, provider)
    _, extra = _spec(project_id, pdf, model, focus, provider)
    try:
        job = await cs.require_approved(session, cost_job_id, project_id=project_id, kind="paper_read", extra=extra)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    try:
        result = await (paper_extract.extract_google(client, model, pdf, focus) if provider == "google"
                        else paper_extract.extract(client, model, pdf, focus))
    except paper_extract.Refused as exc:
        usage = exc.args[1] if len(exc.args) > 1 else {}
        await _charge(session, job, usage, model, note="refused", provider=provider)
        await cs.finish(session, job, "failed")
        raise api_error(422, "paper_ai_refused", category=exc.args[0] if exc.args else None) from exc
    except Exception as exc:  # noqa: BLE001 — 오류 응답은 보통 청구되지 않음(공급자 청구 화면에서 확인)
        await cs.finish(session, job, "failed")
        raise _ai_error(exc) from exc
    await _charge(session, job, {"input_tokens": result["usage"]["input_tokens"], "output_tokens": result["usage"]["output_tokens"],
                                 "model": result.get("model")}, model, provider=provider)
    await cs.finish(session, job, "completed")
    result["cost_job"] = await cs.job_out(session, job)
    paper_extract.log_request(settings.storage_dir / "ai_requests.jsonl", project_id=project_id, filename=file.filename or "paper.pdf",
                              pdf=pdf, result=result)
    await asyncio.to_thread(storage.save_bytes, pdf)
    result["disclosure"] = publication_rules.disclosures(publication, [FEATURE])
    result["read"] = library.save_read(settings.storage_dir, sha256=hashlib.sha256(pdf).hexdigest(), file=file.filename or "paper.pdf",
                                       pages=len(paper_extract.quotes.page_texts(pdf)), kind="structure",
                                       project_id=project_id, provider=provider, focus=focus, result=result)
    return result


@router.get("/papers/library")
async def paper_library(settings: Settings = Depends(get_settings), storage: LocalStorage = Depends(get_storage)):
    """논문 보관함: 읽은 논문과 읽기 요약(모든 프로젝트 · 모드 공통). has_source = 원본 PDF 도 있는지."""
    return [{**p, "has_source": storage.has_original(p["sha256"])} for p in library.listing(settings.storage_dir)]


@router.get("/papers/library/{sha256}/source.pdf")
async def paper_source(sha256: str = PathParam(pattern=r"^[0-9a-f]{64}$"), storage: LocalStorage = Depends(get_storage)):
    """보관한 논문 원본. 실린 그림을 다시 열거나 새 방식으로 읽을 때 PDF 를 또 넣지 않아도 되게."""
    if not storage.has_original(sha256):
        raise api_error(404, "paper_source_missing")
    return FileResponse(storage.original_path(sha256), media_type="application/pdf")


@router.get("/papers/library/{sha256}/reads/{read_id}")
async def paper_read(sha256: str, read_id: str, settings: Settings = Depends(get_settings)):
    """읽은 결과 하나(값 · 쪽 · 인용 · 확인 여부 · 단계 · 줄거리). 다시 쓰는 데 돈이 들지 않는다."""
    try:
        read = library.get_read(settings.storage_dir, sha256, read_id)
    except ValueError:
        read = None
    if read is None:
        raise api_error(404, "paper_read_not_found")
    return read
