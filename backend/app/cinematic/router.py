"""시네마틱 AI 영상 API: 견적(비용 작업 하나) → 실행(제출처 규정 · 비용 승인 확인, 뒤에서 토막 만들기 · 이어 붙이기) → 진행 상황."""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.cinematic import service as cine
from app.config import Settings
from app.costs import service as cs
from app.costs.models import CostJob
from app.deps import get_session, get_settings, get_storage
from app.errors import api_error
from app.genmedia import service as gm
from app.genmedia.router import _client, _folder, _project
from app.projects.scene import Scene
from app.publication import rules as publication_rules
from app.render.models import Render
from app.storage.local import LocalStorage
from app.storyboard.schema import Storyboard

router = APIRouter(tags=["cinematic"])
FEATURE = "ai_video"
KIND = "ai_cinematic"


class CinematicIn(BaseModel):
    storyboard: Storyboard | None = None  # 없으면 장면 만들기 때 저장한 줄거리
    resolution: Literal["720p", "1080p", "4k"] = "1080p"


class CinematicRun(CinematicIn):
    cost_job_id: int
    stills: list[int] = Field(min_length=1, max_length=20)  # 장면마다 Blender 참고 그림(렌더 번호)


def storyboard_path(settings: Settings, project_id: int) -> Path:
    return settings.storage_dir / "storyboards" / f"{project_id}.json"


def _storyboard(settings: Settings, project_id: int, given: Storyboard | None) -> Storyboard:
    if given is not None:
        return given
    path = storyboard_path(settings, project_id)
    if not path.is_file():
        raise api_error(404, "cinematic_no_storyboard")
    return Storyboard.model_validate_json(path.read_text(encoding="utf-8"))


def _extra(sb: Storyboard, resolution: str) -> dict:
    """승인 대상: 줄거리(장면 · 프롬프트)나 화질이 바뀌면 다시 승인."""
    digest = hashlib.sha256(json.dumps(cine.plan(sb), sort_keys=True).encode()).hexdigest()
    return {"resolution": resolution, "plan": digest}


def _runs(settings: Settings, project_id: int) -> Path:
    return _folder(settings, project_id) / "cinematic"


def _save(path: Path, state: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return state


@router.post("/projects/{project_id}/cinematic/estimate")
async def estimate(project_id: int, body: CinematicIn, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """장면마다 토막 길이 · 요금(공식 계산식) → 비용 작업 하나(승인 대기). 돈은 들지 않는다."""
    project = await _project(session, project_id)
    sb = _storyboard(settings, project_id, body.storyboard)
    clips = cine.plan(sb)
    cost = cine.total_cost(clips, body.resolution)
    extra = _extra(sb, body.resolution)
    item = {"service": "video_api", "amount_usd": cost["usd"], "name": gm.VIDEO_MODEL, "source": gm.SOURCE}
    key = f"cinematic:{project_id}:{hashlib.sha256(json.dumps(extra, sort_keys=True).encode()).hexdigest()[:32]}"
    try:
        job, checks = await cs.estimate(session, project_id=project_id, kind=KIND, title=f"AI cinematic: {sb.title[:60]} ({body.resolution})",
                                        items=[item], idempotency_key=key, extra=extra, minutes=2.0 * len(clips))
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    publication = Scene.model_validate(project.scene).publication.model_dump()
    return {"clips": [{k: c[k] for k in ("index", "seconds", "title", "still_time")} for c in clips], "cost": cost,
            "publication": publication_rules.feature_state(publication, FEATURE), "cost_job": await cs.job_out(session, job, checks)}


@router.post("/projects/{project_id}/cinematic/run", status_code=202)
async def run(project_id: int, body: CinematicRun, request: Request, session: AsyncSession = Depends(get_session),
              settings: Settings = Depends(get_settings), storage: LocalStorage = Depends(get_storage)):
    project = await _project(session, project_id)
    publication = Scene.model_validate(project.scene).publication.model_dump()
    try:
        publication_rules.require(publication, FEATURE)
    except publication_rules.NotConfirmed as exc:
        raise api_error(409, "publication_not_confirmed", feature=FEATURE, level=exc.state["level"], state=exc.state["state"]) from exc
    sb = _storyboard(settings, project_id, body.storyboard)
    clips = cine.plan(sb)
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
        job = await cs.require_approved(session, body.cost_job_id, project_id=project_id, kind=KIND, extra=_extra(sb, body.resolution))
    except cs.CostError as exc:
        raise api_error(exc.http, exc.code, **exc.params) from exc
    client = _client(request)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "_" + secrets.token_hex(3)
    path = _runs(settings, project_id) / f"{run_id}.json"
    state = _save(path, {"id": run_id, "state": "generating", "done": 0, "total": len(clips), "cost_so_far": 0.0, "message": "",
                         "media_id": None, "resolution": body.resolution, "cost_job_id": job.id,
                         "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    task = asyncio.create_task(produce(request.app, project_id, path, clips, references, body.resolution, job.id, client, publication))
    tasks = getattr(request.app.state, "cinematic_tasks", None)
    if tasks is None:
        tasks = request.app.state.cinematic_tasks = set()
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return state


@router.get("/projects/{project_id}/cinematic/runs")
async def runs(project_id: int, settings: Settings = Depends(get_settings)):
    folder = _runs(settings, project_id)
    if not folder.is_dir():
        return []
    items = [json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")]
    return sorted(items, key=lambda r: r["id"], reverse=True)[:20]


async def produce(app, project_id: int, path: Path, clips: list[dict], references: list[bytes], resolution: str, job_id: int,
                  client, publication: dict) -> None:
    """뒤에서: 토막마다 만들고 바로 비용 기록 → 이어 붙이기 → AI 생성물 목록에 저장. 실패해도 이미 쓴 비용은 남긴다."""
    db = app.state.db
    settings = app.state.settings
    state = json.loads(path.read_text(encoding="utf-8"))
    work = path.parent / state["id"]
    work.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    final_status = "failed"
    try:
        for clip, reference in zip(clips, references):
            data, usage = await asyncio.to_thread(cine.generate_clip, client, clip, resolution, reference)
            planned = cine.clip_cost(clip, resolution)
            out_tokens = int(usage.get("output_tokens") or planned["output_tokens"])
            in_tokens = int(usage.get("input_tokens") or planned["input_tokens"])
            amount = out_tokens / 1e6 * gm.VIDEO_OUTPUT_PER_M + in_tokens / 1e6 * gm.VIDEO_INPUT_PER_M
            async with db.sessions() as session:
                job = await session.get(CostJob, job_id)
                await cs.record(session, job, service="video_api", provider="google", model=gm.VIDEO_MODEL, amount_usd=amount,
                                input_tokens=in_tokens, output_tokens=out_tokens,
                                note=f"cinematic clip {clip['index'] + 1}/{len(clips)}" + ("" if usage else " (official per-second formula)"))
            file = work / f"clip_{clip['index']:02d}.mp4"
            file.write_bytes(data)
            files.append(file)
            state.update(done=len(files), cost_so_far=round(state["cost_so_far"] + amount, 4))
            _save(path, state)
        _save(path, {**state, "state": "assembling"})
        out = work / "cinematic.mp4"
        await asyncio.to_thread(cine.assemble, work, files, [(c["title"], c["subtitle"]) for c in clips], out)
        info = gm.store(_folder(settings, project_id), "video", out.read_bytes(),
                        {"prompt": "cinematic storyboard", "model": gm.VIDEO_MODEL, "cinematic": True, "resolution": resolution,
                         "seconds": sum(c["seconds"] for c in clips), "clips": len(clips), "cost_usd": state["cost_so_far"], "cost_job_id": job_id,
                         "disclosure": publication_rules.disclosures(publication, [FEATURE])})
        state.update(state="done", media_id=info["id"], message="")
        final_status = "completed"
    except Exception as exc:  # noqa: BLE001 — 사용자에게 보여 줄 짧은 이유만 남김
        state.update(state="failed", message=str(exc)[:300])
    finally:
        _save(path, state)
        async with db.sessions() as session:
            job = await session.get(CostJob, job_id)
            if job is not None and job.job_status not in ("completed", "failed", "cancelled"):
                await cs.finish(session, job, final_status)
        if state["state"] == "done":
            shutil.rmtree(work, ignore_errors=True)
