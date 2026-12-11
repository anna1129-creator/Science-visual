"""논문에 묻기 API.

1. POST /papers/rag/index — PDF 를 쪽 단위 조각으로 색인(내 컴퓨터의 임베딩, 돈 안 듦). 색인과 쪽마다 글자를 보관함 폴더에 둔다.
   (PDF 파일은 여전히 저장하지 않는다. 인용을 원문과 대조하려면 쪽 글자가 있어야 해서 글자만 남긴다.)
2. POST /projects/{id}/papers/{sha256}/ask/estimate — 질문으로 찾은 조각까지 넣은 프롬프트 길이로 견적, 비용 작업(승인 대기)
3. POST /projects/{id}/papers/{sha256}/ask — 승인된 비용 작업이 있어야 모델을 부른다. 답 · 인용 확인 · 근거 쪽을 돌려주고 기록한다.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.lazy import lazy
from app.config import Settings
from app.costs import service as cs
from app.deps import get_session, get_settings
from app.errors import api_error
from app.llm import provider as llm_provider
from app.papers import library
from app.papers.router import FEATURE, _ai_error, _charge, _pdf, _project
from app.projects.scene import Scene
from app.publication import rules as publication_rules

embed = lazy("app.rag.embed")
index = lazy("app.rag.index")
qa = lazy("app.rag.qa")

router = APIRouter(tags=["rag"])
PAGES_FILE = "rag_pages.json"
MAX_QUESTION = 500
CHARS_PER_TOKEN = 3  # 견적은 넉넉히: 영어는 보통 토큰당 4자 안팎


def _embeddings(request: Request, settings: Settings):
    injected = getattr(request.app.state, "rag_embeddings", None)
    return injected if injected is not None else embed.LocalEmbeddings(cache_dir=str(settings.storage_dir / "models"))


def _chat(request: Request, provider: str, model: str):
    injected = getattr(request.app.state, "rag_chat_model", None)
    if injected is not None:
        return injected
    if not llm_provider.key_configured(provider):
        raise api_error(400, "paper_ai_key_missing" if provider == "anthropic" else "genmedia_key_missing")
    return qa.chat_model(provider, model)


def _load(request: Request, settings: Settings, sha256: str):
    """(색인, 쪽 글자). 색인이 없으면 404."""
    try:
        store = index.load(settings.storage_dir, sha256, _embeddings(request, settings))
    except ValueError:
        store = None
    if store is None:
        raise api_error(404, "paper_index_not_found")
    pages = json.loads((library.folder(settings.storage_dir, sha256) / PAGES_FILE).read_text(encoding="utf-8"))
    return store, pages


def _question(text: str) -> str:
    text = text.strip()
    if not text:
        raise api_error(422, "paper_question_empty")
    return text[:MAX_QUESTION]


def _spec(project_id: int, sha256: str, provider: str, model: str, question: str) -> tuple[str, dict]:
    extra = {"sha256": sha256, "provider": provider, "model": model, "question": question, "prompt": qa.SYSTEM[:40]}
    key = f"paper_ask:{project_id}:{sha256[:20]}:{hashlib.sha256(repr(sorted(extra.items())).encode()).hexdigest()[:20]}"
    return key, extra


@router.post("/papers/rag/index")
async def build_index(request: Request, file: UploadFile = File(...), settings: Settings = Depends(get_settings)):
    pdf = await _pdf(file)
    sha256 = hashlib.sha256(pdf).hexdigest()
    try:
        store, pages = await asyncio.to_thread(index.build, pdf, file.filename or "paper.pdf", _embeddings(request, settings))
    except ValueError as exc:
        raise api_error(422, "paper_no_text") from exc
    await asyncio.to_thread(index.save, store, settings.storage_dir, sha256)
    (library.folder(settings.storage_dir, sha256) / PAGES_FILE).write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    return {"sha256": sha256, "pages": len(pages), "chunks": len(store.store)}


@router.post("/projects/{project_id}/papers/{sha256}/ask/estimate")
async def ask_estimate(project_id: int, sha256: str, request: Request, question: str = Form(...),
                       session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    await _project(session, project_id)
    question = _question(question)
    store, _ = _load(request, settings, sha256)
    provider, model = llm_provider.current(settings.paper_model)
    prompt = await asyncio.to_thread(qa.prompt_text, store, question)
    input_tokens = len(prompt) // CHARS_PER_TOKEN + 200  # 구조화 출력용 도구 설명 몫
    key, extra = _spec(project_id, sha256, provider, model, question)
    item = {"service": "llm_api", "provider": provider, "model": model, "input_tokens": input_tokens,
            "output_tokens": qa.MAX_OUTPUT_TOKENS, "output_is_upper_bound": True}
    try:
        job, state = await cs.estimate(session, project_id=project_id, kind="paper_ask", title=f"Ask paper: {question}"[:200],
                                       items=[item], idempotency_key=key, extra=extra, minutes=0.5)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    return {"input_tokens": input_tokens, "input_exact": False, "cost_job": await cs.job_out(session, job, state)}


@router.post("/projects/{project_id}/papers/{sha256}/ask")
async def ask(project_id: int, sha256: str, request: Request, question: str = Form(...), cost_job_id: int | None = Form(None),
              session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    project = await _project(session, project_id)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE)
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE, level=exc.state["level"], state=exc.state["state"]) from exc
    question = _question(question)
    store, pages = _load(request, settings, sha256)
    provider, model = llm_provider.current(settings.paper_model)
    llm = _chat(request, provider, model)
    _, extra = _spec(project_id, sha256, provider, model, question)
    try:
        job = await cs.require_approved(session, cost_job_id, project_id=project_id, kind="paper_ask", extra=extra)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    try:
        result = await asyncio.to_thread(qa.ask, store, pages, question, llm)
    except qa.Unparsed as exc:
        await _charge(session, job, exc.args[0] if exc.args else {}, model, note="answer not parsed", provider=provider)
        await cs.finish(session, job, "failed")
        raise api_error(502, "paper_answer_unparsed") from exc
    except Exception as exc:  # noqa: BLE001 — 공급자 오류만 바꾸고 나머지는 다시 올림
        await cs.finish(session, job, "failed")
        raise _ai_error(exc) from exc
    await _charge(session, job, {**result["usage"], "model": model}, model, provider=provider)
    await cs.finish(session, job, "completed")
    now = datetime.now(timezone.utc)
    record = {"id": now.strftime("%Y%m%d%H%M%S") + "_" + secrets.token_hex(3), "created_at": now.isoformat(timespec="seconds"),
              "project_id": project_id, "provider": provider, "model": model, "question": question, **result}
    asks = library.folder(settings.storage_dir, sha256) / "asks"
    asks.mkdir(parents=True, exist_ok=True)
    (asks / f"{record['id']}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return {**record, "cost_job": await cs.job_out(session, job),
            "disclosure": publication_rules.disclosures(publication, [FEATURE])}
