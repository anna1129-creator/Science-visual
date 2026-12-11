"""시네마틱 AI 영상 API.

- 견적(무료): 장면마다 길이 · 카메라 움직임 · 프롬프트(고칠 수 있음) · 요금 → 비용 작업 하나(승인 대기)
- 실행(제출처 규정 · 비용 승인 확인): 뒤에서 토막 만들기 → 이어 붙이기. 토막 · 참고 그림 · 프롬프트는 보관한다
- 다시 이어 붙이기(무료): 제목 · AI 표시 켜기/끄기, 겹쳐 바뀌기/바로 자르기 — AI 를 다시 부르지 않음
- 장면 하나만 다시 만들기(유료, 장면 하나 값만): 보관한 참고 그림 + (고친) 프롬프트 → 그 토막만 바꾸고 다시 이어 붙이기
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.lazy import lazy
from app.cinematic import service as cine
from app.config import Settings
from app.costs import service as cs
from app.costs.models import CostJob
from app.deps import get_session, get_settings, get_storage
from app.errors import api_error
from app.genmedia import service as gm
from app.genmedia.router import _client, _folder, _project
from app.projects.scene import Scene
from app.publication import ai_lock
from app.publication import rules as publication_rules
from app.render.models import Render
from app.storage.local import LocalStorage
from app.audio.synth import Mood
from app.storyboard.schema import Storyboard, palette_of

router = APIRouter(tags=["cinematic"])
FEATURE = "ai_video"
KIND = "ai_cinematic"
CLIP_KIND = "ai_cinematic_clip"
RUN_ID = re.compile(r"^[0-9]{14}_[0-9a-f]{6}$")


class AssembleOptions(BaseModel):
    label: bool = False  # 화면에 보이는 'AI 로 만든 연출 영상' 글자(12/11 사용자 결정: 기본 끔). SynthID · 기록은 그대로
    titles: bool = True  # 장면 제목(처음 몇 초)
    transition: Literal["fade", "cut"] = "fade"
    music: Mood | None = None  # 합성 배경음(없으면 소리 없음)
    sfx: bool = False  # 장면 바뀔 때 바람 소리 · 시작 울림


class CinematicIn(BaseModel):
    storyboard: Storyboard | None = None  # 없으면 장면 만들기 때 저장한 줄거리
    resolution: Literal["720p", "1080p", "4k"] = "1080p"
    prompts: list[str] | None = Field(None, max_length=20)  # 장면별로 고친 프롬프트(빈 글 = 자동)


class CinematicRun(CinematicIn):
    cost_job_id: int
    stills: list[int] = Field(min_length=1, max_length=20)  # 장면마다 Blender 참고 그림(렌더 번호)
    options: AssembleOptions = AssembleOptions()


class ClipIn(BaseModel):
    prompt: str | None = Field(None, max_length=cine.PROMPT_MAX)
    cost_job_id: int | None = None


def storyboard_path(settings: Settings, project_id: int) -> Path:
    return settings.storage_dir / "storyboards" / f"{project_id}.json"


def _storyboard(settings: Settings, project_id: int, given: Storyboard | None) -> Storyboard:
    if given is not None:
        return given
    path = storyboard_path(settings, project_id)
    if not path.is_file():
        raise api_error(404, "cinematic_no_storyboard")
    return Storyboard.model_validate_json(path.read_text(encoding="utf-8"))


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _extra(clips: list[dict], resolution: str) -> dict:
    """승인 대상: 장면 · 프롬프트 · 길이 · 화질이 바뀌면 다시 승인."""
    return {"resolution": resolution, "plan": _digest([{k: c[k] for k in ("seconds", "prompt")} for c in clips])}


def _runs(settings: Settings, project_id: int) -> Path:
    return _folder(settings, project_id) / "cinematic"


def _save(path: Path, state: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return state


def _load(settings: Settings, project_id: int, run_id: str) -> tuple[Path, dict]:
    if not RUN_ID.match(run_id):
        raise api_error(404, "cinematic_run_not_found")
    path = _runs(settings, project_id) / f"{run_id}.json"
    if not path.is_file():
        raise api_error(404, "cinematic_run_not_found")
    return path, json.loads(path.read_text(encoding="utf-8"))


def _publication(project) -> dict:
    ai_lock.require_unlocked(project)  # 제출처가 있으면 AI 영상(SynthID · AI 표시)을 만들지 않음
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE)
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE, level=exc.state["level"], state=exc.state["state"]) from exc
    return publication


def _start(request: Request, coro) -> None:
    task = asyncio.create_task(coro)
    tasks = getattr(request.app.state, "cinematic_tasks", None)
    if tasks is None:
        tasks = request.app.state.cinematic_tasks = set()
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def _public(clip: dict) -> dict:
    return {k: clip[k] for k in ("index", "seconds", "title", "still_time", "move", "prompt", "edited")}


@router.post("/projects/{project_id}/cinematic/estimate")
async def estimate(project_id: int, body: CinematicIn, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """장면마다 길이 · 카메라 움직임 · 프롬프트 · 요금(공식 계산식) → 비용 작업 하나(승인 대기). 돈은 들지 않는다."""
    project = await _project(session, project_id)
    ai_lock.require_unlocked(project)
    sb = _storyboard(settings, project_id, body.storyboard)
    clips = cine.plan(sb, body.prompts)
    cost = cine.total_cost(clips, body.resolution)
    extra = _extra(clips, body.resolution)
    item = {"service": "video_api", "amount_usd": cost["usd"], "name": gm.VIDEO_MODEL, "source": gm.SOURCE}
    key = f"cinematic:{project_id}:{_digest(extra)[:32]}"
    try:
        job, checks = await cs.estimate(session, project_id=project_id, kind=KIND, title=f"AI cinematic: {sb.title[:60]} ({body.resolution})",
                                        items=[item], idempotency_key=key, extra=extra, minutes=2.0 * len(clips))
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    publication = Scene.model_validate(project.scene).publication.model_dump()
    return {"clips": [_public(c) for c in clips], "cost": cost, "look": palette_of(sb), "publication": publication_rules.feature_state(publication, FEATURE),
            "cost_job": await cs.job_out(session, job, checks)}


@router.post("/projects/{project_id}/cinematic/run", status_code=202)
async def run(project_id: int, body: CinematicRun, request: Request, session: AsyncSession = Depends(get_session),
              settings: Settings = Depends(get_settings), storage: LocalStorage = Depends(get_storage)):
    project = await _project(session, project_id)
    publication = _publication(project)
    sb = _storyboard(settings, project_id, body.storyboard)
    clips = cine.plan(sb, body.prompts)
    if len(body.stills) != len(clips):
        raise api_error(422, "cinematic_stills_mismatch", shots=len(clips), stills=len(body.stills))
    references = []
    for render_id in body.stills:
        render = await session.get(Render, render_id)
        image = storage.render_dir(render_id) / "image.png"
        if render is None or render.project_id != project_id or render.status != "ready" or not image.is_file():
            raise api_error(409, "cinematic_still_not_ready", render=render_id)
        references.append(image.read_bytes())
    try:
        job = await cs.require_approved(session, body.cost_job_id, project_id=project_id, kind=KIND, extra=_extra(clips, body.resolution))
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    client = _client(request)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "_" + secrets.token_hex(3)
    path = _runs(settings, project_id) / f"{run_id}.json"
    work = path.parent / run_id
    work.mkdir(parents=True, exist_ok=True)
    for clip, ref in zip(clips, references):
        (work / f"ref_{clip['index']:02d}.png").write_bytes(ref)  # 장면 하나만 다시 만들 때 다시 그리지 않으려고 보관
    state = _save(path, {"id": run_id, "state": "generating", "done": 0, "total": len(clips), "cost_so_far": 0.0, "message": "",
                         "media_id": None, "resolution": body.resolution, "cost_job_id": job.id, "options": body.options.model_dump(),
                         "clips": [{**_public(c), "subtitle": c["subtitle"], "ready": False} for c in clips],
                         "disclosure": publication_rules.disclosures(publication, [FEATURE]),
                         "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    _start(request, produce(request.app, project_id, path, [c["index"] for c in clips], body.resolution, job.id, client))
    return state


@router.get("/projects/{project_id}/cinematic/runs")
async def runs(project_id: int, settings: Settings = Depends(get_settings)):
    folder = _runs(settings, project_id)
    if not folder.is_dir():
        return []
    items = [json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")]
    return sorted(items, key=lambda r: r["id"], reverse=True)[:20]


async def _record(db, job_id: int, clip: dict, resolution: str, usage: dict, note: str) -> float:
    planned = cine.clip_cost(clip, resolution)
    out_tokens = int(usage.get("output_tokens") or planned["output_tokens"])
    in_tokens = int(usage.get("input_tokens") or planned["input_tokens"])
    amount = out_tokens / 1e6 * gm.VIDEO_OUTPUT_PER_M + in_tokens / 1e6 * gm.VIDEO_INPUT_PER_M
    async with db.sessions() as session:
        job = await session.get(CostJob, job_id)
        await cs.record(session, job, service="video_api", provider="google", model=gm.VIDEO_MODEL, amount_usd=amount,
                        input_tokens=in_tokens, output_tokens=out_tokens, note=note + ("" if usage else " (official per-second formula)"))
    return amount


async def _finish_job(db, job_id: int, status: str) -> None:
    async with db.sessions() as session:
        job = await session.get(CostJob, job_id)
        if job is not None and job.job_status not in ("completed", "failed", "cancelled"):
            await cs.finish(session, job, status)


async def _assemble_and_store(app, project_id: int, path: Path, state: dict) -> dict:
    """보관한 토막으로 이어 붙여 AI 생성물 목록에 저장(무료). state 를 고쳐 돌려준다."""
    settings = app.state.settings
    work = path.parent / state["id"]
    files = [work / f"clip_{c['index']:02d}.mp4" for c in state["clips"]]
    if not all(f.is_file() for f in files):
        raise RuntimeError("missing clips")
    out = work / "cinematic.mp4"
    opts = state["options"]
    await asyncio.to_thread(cine.assemble, work, files, [(c["title"], c["subtitle"]) for c in state["clips"]], out,
                            label=opts["label"], show_titles=opts["titles"], transition=opts["transition"],
                            music=opts.get("music"), sfx=opts.get("sfx", False))
    info = gm.store(_folder(settings, project_id), "video", out.read_bytes(),
                    {"prompt": "cinematic storyboard", "model": gm.VIDEO_MODEL, "cinematic": True, "run_id": state["id"], "resolution": state["resolution"],
                     "seconds": sum(c["seconds"] for c in state["clips"]), "clips": len(state["clips"]), "options": opts,
                     "cost_usd": state["cost_so_far"], "cost_job_id": state["cost_job_id"], "disclosure": state.get("disclosure", [])})
    out.unlink(missing_ok=True)
    state.update(state="done", media_id=info["id"], message="")
    return state


async def produce(app, project_id: int, path: Path, indexes: list[int], resolution: str, job_id: int, client) -> None:
    """뒤에서: 고른 장면의 토막을 만들고 바로 비용 기록 → 이어 붙이기. 실패해도 이미 쓴 비용은 남긴다."""
    db = app.state.db
    state = json.loads(path.read_text(encoding="utf-8"))
    work = path.parent / state["id"]
    status = "failed"
    try:
        for index in indexes:
            clip = state["clips"][index]
            reference = (work / f"ref_{index:02d}.png").read_bytes()
            data, usage = await asyncio.to_thread(cine.generate_clip, client, clip, resolution, reference)
            amount = await _record(db, job_id, clip, resolution, usage, f"cinematic clip {index + 1}/{len(state['clips'])}")
            (work / f"clip_{index:02d}.mp4").write_bytes(data)
            clip["ready"] = True
            state.update(done=state["done"] + 1 if state["state"] == "generating" else state["done"], cost_so_far=round(state["cost_so_far"] + amount, 4))
            _save(path, state)
        _save(path, {**state, "state": "assembling"})
        state = await _assemble_and_store(app, project_id, path, state)
        status = "completed"
    except Exception as exc:  # noqa: BLE001 — 사용자에게 보여 줄 짧은 이유만 남김
        state.update(state="failed", message=str(exc)[:300])
    finally:
        _save(path, state)
        await _finish_job(db, job_id, status)


@router.post("/projects/{project_id}/cinematic/runs/{run_id}/assemble", status_code=202)
async def reassemble(project_id: int, run_id: str, body: AssembleOptions, request: Request, session: AsyncSession = Depends(get_session),
                     settings: Settings = Depends(get_settings)):
    """다시 이어 붙이기(무료): 제목 · AI 표시 · 전환만 바꾼다. AI 를 부르지 않는다. 제출처가 있으면 AI 영상을 새로 내보내지 않음."""
    ai_lock.require_unlocked(await _project(session, project_id))
    path, state = _load(settings, project_id, run_id)
    if state["state"] not in ("done", "failed") or not all(c.get("ready") for c in state["clips"]):
        raise api_error(409, "cinematic_not_ready")
    state.update(options=body.model_dump(), state="assembling", message="")
    _save(path, state)

    async def go():
        current = json.loads(path.read_text(encoding="utf-8"))
        try:
            current = await _assemble_and_store(request.app, project_id, path, current)
        except Exception as exc:  # noqa: BLE001
            current.update(state="failed", message=str(exc)[:300])
        _save(path, current)

    _start(request, go())
    return state


def _clip_for(state: dict, index: int, prompt: str | None) -> dict:
    if not 0 <= index < len(state["clips"]):
        raise api_error(404, "cinematic_clip_not_found")
    clip = dict(state["clips"][index])
    if prompt is not None and prompt.strip():
        clip.update(prompt=prompt.strip()[: cine.PROMPT_MAX], edited=True)
    return clip


@router.post("/projects/{project_id}/cinematic/runs/{run_id}/clips/{index}/estimate")
async def clip_estimate(project_id: int, run_id: str, index: int, body: ClipIn, session: AsyncSession = Depends(get_session),
                        settings: Settings = Depends(get_settings)):
    """장면 하나만 다시 만들 때의 요금(무료 견적) → 비용 작업(승인 대기)."""
    ai_lock.require_unlocked(await _project(session, project_id))
    _, state = _load(settings, project_id, run_id)
    clip = _clip_for(state, index, body.prompt)
    cost = cine.clip_cost(clip, state["resolution"])
    extra = {"run": run_id, "index": index, "resolution": state["resolution"], "prompt": _digest(clip["prompt"])}
    item = {"service": "video_api", "amount_usd": cost["usd"], "name": gm.VIDEO_MODEL, "source": gm.SOURCE}
    try:
        job, checks = await cs.estimate(session, project_id=project_id, kind=CLIP_KIND, title=f"AI cinematic scene {index + 1}: {clip['title'][:50]}",
                                        items=[item], idempotency_key=f"cinematic-clip:{project_id}:{_digest(extra)[:32]}", extra=extra, minutes=2.0)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    return {"clip": _public(clip), "cost": cost, "cost_job": await cs.job_out(session, job, checks)}


@router.post("/projects/{project_id}/cinematic/runs/{run_id}/clips/{index}/regenerate", status_code=202)
async def clip_regenerate(project_id: int, run_id: str, index: int, body: ClipIn, request: Request, session: AsyncSession = Depends(get_session),
                          settings: Settings = Depends(get_settings)):
    """장면 하나만 다시 만들기(승인한 그 장면 값만) → 그 토막을 바꾸고 다시 이어 붙이기."""
    project = await _project(session, project_id)
    _publication(project)
    path, state = _load(settings, project_id, run_id)
    if state["state"] in ("generating", "assembling"):
        raise api_error(409, "cinematic_busy")
    clip = _clip_for(state, index, body.prompt)
    extra = {"run": run_id, "index": index, "resolution": state["resolution"], "prompt": _digest(clip["prompt"])}
    try:
        job = await cs.require_approved(session, body.cost_job_id, project_id=project_id, kind=CLIP_KIND, extra=extra)
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    client = _client(request)
    state["clips"][index].update(prompt=clip["prompt"], edited=clip["edited"])
    state.update(state="regenerating", message="", cost_job_id=state["cost_job_id"])
    _save(path, state)
    _start(request, produce(request.app, project_id, path, [index], state["resolution"], job.id, client))
    return state
