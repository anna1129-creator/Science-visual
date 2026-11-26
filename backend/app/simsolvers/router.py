"""과학 시뮬레이션 스튜디오 API: 모델 목록 · 조건 확인 · 실행(내 컴퓨터, 무료) · 결과 · 검증 · 영상 · CSV.

결과에는 늘 '계산 결과'(엔진 이름 · 설정 · 검증)가 붙는다. AI 영상으로 계산을 대신하지 않는다.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import secrets
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.deps import get_session, get_settings
from app.errors import api_error
from app.projects.models import Project
from app.simsolvers import models as sims

router = APIRouter(tags=["simsolvers"])
RUN_ID = r"^[0-9]{14}_[0-9a-f]{6}$"


class SimIn(BaseModel):
    model: str = Field(max_length=40)
    params: dict = Field(default_factory=dict)
    label: str = Field("", max_length=120)


def _folder(settings: Settings, project_id: int) -> Path:
    return settings.storage_dir / "sims" / str(int(project_id))


async def _project(session: AsyncSession, project_id: int) -> None:
    if await session.get(Project, project_id) is None:
        raise api_error(404, "project_not_found")


def _err(exc: sims.SimError):
    return api_error(422, exc.code, **exc.params)


@router.get("/simulation/models")
async def models():
    return [{"id": m.id, "engine": m.engine, "params": m.params} for m in sims.MODELS.values()]


@router.post("/projects/{project_id}/sims/check")
async def check(project_id: int, body: SimIn, session: AsyncSession = Depends(get_session)):
    """실행하지 않고 설정 확인: 시간 간격 · 단계 수 · 안정 조건 · 알림."""
    await _project(session, project_id)
    try:
        params = sims.clean(body.model, body.params)
        return {"params": params, "plan": sims.MODELS[body.model].plan(params)}
    except sims.SimError as exc:
        raise _err(exc) from exc


def _plain(value):
    """NumPy 값(np.bool_ · np.float64 · 배열)을 JSON 으로 쓸 수 있는 파이썬 값으로."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return value


def _save(path: Path, meta: dict) -> dict:
    """한 번에 바꿔 쓰기(읽는 쪽이 반쯤 쓴 파일을 보지 않게)."""
    import os

    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(_plain(meta), ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return meta


def _execute(folder: Path, meta: dict) -> None:
    """작업 스레드에서: 계산 → 결과 파일 · 검증 저장."""
    path = folder / "meta.json"
    model = sims.MODELS[meta["model"]]

    def progress(done: int, total: int) -> None:
        meta["progress"] = round(done / max(total, 1), 3)
        _save(path, meta)

    try:
        out = model.run(meta["params"], progress)
        np.savez_compressed(folder / "result.npz", **out["arrays"])
        meta.update(status="done", progress=1.0, checks=out["checks"], warnings=out["warnings"], plan=out["plan"], summary=out["summary"],
                    series=out["series"], profile=out.get("profile"), passed=all(c["passed"] for c in out["checks"]),
                    finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    except sims.SimError as exc:
        meta.update(status="failed", error={"code": exc.code, "params": exc.params})
    except Exception as exc:  # noqa: BLE001 — 계산 오류는 기록만
        meta.update(status="failed", error={"code": "sim_failed", "params": {"message": str(exc)[:200]}})
    _save(path, meta)


@router.post("/projects/{project_id}/sims", status_code=202)
async def run(project_id: int, body: SimIn, request: Request, session: AsyncSession = Depends(get_session),
              settings: Settings = Depends(get_settings)):
    """계산 실행(이 컴퓨터, 돈이 들지 않음). 결과는 '계산 결과'로 표시된다."""
    await _project(session, project_id)
    try:
        params = sims.clean(body.model, body.params)
        sims.MODELS[body.model].plan(params)
    except sims.SimError as exc:
        raise _err(exc) from exc
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "_" + secrets.token_hex(3)
    folder = _folder(settings, project_id) / run_id
    folder.mkdir(parents=True, exist_ok=True)
    meta = _save(folder / "meta.json", {"id": run_id, "model": body.model, "engine": sims.MODELS[body.model].engine, "label": body.label,
                                       "params": params, "status": "running", "progress": 0.0, "kind": "computed",
                                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    task = asyncio.create_task(asyncio.to_thread(_execute, folder, dict(meta)))
    tasks = getattr(request.app.state, "sim_tasks", None)
    if tasks is None:
        tasks = request.app.state.sim_tasks = set()
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return meta


def _meta(settings: Settings, project_id: int, run_id: str) -> tuple[Path, dict]:
    import re

    if not re.match(RUN_ID, run_id):
        raise api_error(404, "sim_run_not_found")
    folder = _folder(settings, project_id) / run_id
    if not (folder / "meta.json").is_file():
        raise api_error(404, "sim_run_not_found")
    return folder, json.loads((folder / "meta.json").read_text(encoding="utf-8"))


@router.get("/projects/{project_id}/sims")
async def runs(project_id: int, settings: Settings = Depends(get_settings)):
    base = _folder(settings, project_id)
    if not base.is_dir():
        return []
    items = []
    for path in base.glob("*/meta.json"):
        meta = json.loads(path.read_text(encoding="utf-8"))
        items.append({k: meta.get(k) for k in ("id", "model", "engine", "label", "status", "progress", "passed", "created_at", "kind", "summary", "error")})
    return sorted(items, key=lambda m: m["id"], reverse=True)


@router.get("/projects/{project_id}/sims/{run_id}")
async def result(project_id: int, run_id: str, settings: Settings = Depends(get_settings)):
    _, meta = _meta(settings, project_id, run_id)
    return meta


@router.get("/projects/{project_id}/sims/{run_id}/frame/{index}")
async def frame(project_id: int, run_id: str, index: int, settings: Settings = Depends(get_settings)):
    """확산 결과 한 장면(2D 농도, 화면용)."""
    folder, meta = _meta(settings, project_id, run_id)
    if meta.get("status") != "done" or meta["model"] != "diffusion2d":
        raise api_error(409, "sim_no_frames")
    with np.load(folder / "result.npz") as data:
        frames, x, times = data["frames"], data["x"], data["times"]
        k = max(0, min(index, len(frames) - 1))
        return {"index": k, "count": int(len(frames)), "time": float(times[k]), "x": x.tolist(), "c": frames[k].round(6).tolist(),
                "c_max": float(frames.max())}


@router.get("/projects/{project_id}/sims/{run_id}/csv")
async def series_csv(project_id: int, run_id: str, settings: Settings = Depends(get_settings)):
    _, meta = _meta(settings, project_id, run_id)
    series = meta.get("series") or {}
    buf = io.StringIO()
    buf.write(f"# computed with {meta['engine']} · model {meta['model']} · params {json.dumps(meta['params'])}\n")
    writer = csv.writer(buf)
    writer.writerow(list(series))
    for row in zip(*series.values()):
        writer.writerow(row)
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="sim_{run_id}.csv"'})


def _video(folder: Path, meta: dict) -> bytes:
    """계산 결과 영상(확산: 농도 지도, 성장: 반지름 곡선). 화면에 '계산 결과 · 엔진'을 적는다."""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    from app.render.pipeline import _ffmpeg

    label = f"Computed result · {meta['engine']} · not an AI animation"
    with np.load(folder / "result.npz") as data, tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        if meta["model"] == "diffusion2d":
            frames, x, times = data["frames"], data["x"] * 1e6, data["times"]
            vmax = float(frames.max()) or 1.0
            for i, f in enumerate(frames):
                fig = Figure(figsize=(12.8, 7.2), dpi=100)
                ax = fig.add_subplot(111)
                im = ax.imshow(f.T, origin="lower", extent=[x[0], x[-1], x[0], x[-1]], cmap="viridis", vmin=0, vmax=vmax)
                fig.colorbar(im, ax=ax, label="c [mol/m³]")
                ax.set_xlabel("x [µm]")
                ax.set_ylabel("y [µm]")
                ax.set_title(f"t = {times[i]:.3e} s")
                fig.text(0.01, 0.01, label, fontsize=9, color="#555")
                fig.savefig(out_dir / f"f_{i:05d}.png")
            fps = max(6, min(30, len(frames) // 4))
        else:
            t, radius, analytic = data["t"], data["radius"] * 1e9, data["analytic"] * 1e9
            n = 72
            for i in range(n):
                k = max(2, round(len(t) * (i + 1) / n))
                fig = Figure(figsize=(12.8, 7.2), dpi=100)
                ax = fig.add_subplot(111)
                ax.plot(t, analytic, color="#999", ls="--", lw=1, label="analytic")
                ax.plot(t[:k], radius[:k], color="#0072B2", lw=2.5, label="computed (solve_ivp)")
                ax.set_xlim(t[0], t[-1])
                ax.set_ylim(0, radius.max() * 1.1)
                ax.set_xlabel("t [s]")
                ax.set_ylabel("R [nm]")
                ax.legend(loc="lower right")
                fig.text(0.01, 0.01, label, fontsize=9, color="#555")
                fig.savefig(out_dir / f"f_{i:05d}.png")
            fps = 24
        target = out_dir / "sim.mp4"
        done = subprocess.run([_ffmpeg(), "-y", "-framerate", str(fps), "-i", str(out_dir / "f_%05d.png"), "-vf", "scale=1280:720,format=yuv420p",
                               "-c:v", "libx264", "-crf", "18", "-movflags", "+faststart", str(target)], capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError(done.stderr[-300:])
        return target.read_bytes()


@router.get("/projects/{project_id}/sims/{run_id}/video")
async def video(project_id: int, run_id: str, settings: Settings = Depends(get_settings)):
    folder, meta = _meta(settings, project_id, run_id)
    if meta.get("status") != "done":
        raise api_error(409, "sim_not_done")
    body = await asyncio.to_thread(_video, folder, meta)
    return Response(body, media_type="video/mp4", headers={"Content-Disposition": f'attachment; filename="sim_{run_id}.mp4"'})


@router.delete("/projects/{project_id}/sims/{run_id}", status_code=204)
async def remove(project_id: int, run_id: str, settings: Settings = Depends(get_settings)):
    folder, _ = _meta(settings, project_id, run_id)
    shutil.rmtree(folder, ignore_errors=True)
    return Response(status_code=204)
