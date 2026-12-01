"""RunPod 자동 렌더: pod 만들기 → 서버 준비 기다리기 → 꾸러미 보내기 → 진행 보기 → 프레임 가져오기 → pod 지우기 · 지운 것 확인 → 비용 기록.

비용 규칙
- 이 렌더의 GPU 비용 작업은 꾸러미를 만들 때 이미 승인됐다(render.settings.cost). 여기서는 그 범위 안에서만 돈을 쓴다.
- 도는 동안 '지금까지 시간 × 시간당 단가'가 승인 금액을 넘으면 바로 pod 를 지우고 멈춘다(넘는 비용은 다시 승인).
- 끝 · 실패 · 취소 모두 pod 를 지우고, GET 으로 정말 없어졌는지(404 또는 TERMINATED) 확인해 기록한다.
- 실제 비용 = pod runtime.uptime(초) × cost(시간당) — RunPod 은 초 단위로 청구(가격 페이지). 공급자 청구로 나중에 확정.
"""

from __future__ import annotations

import asyncio
import base64
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.costs import service as cs
from app.costs.models import CostJob
from app.final import service as final
from app.gpu.models import GpuRun
from app.gpu.runpod import PodServer, RunPodError, pod_image
from app.render.models import Render

SERVER_SCRIPT = Path(__file__).resolve().parents[3] / "cloud" / "svs_pod_server.py"
POLL = {"start": 10.0, "render": 15.0, "start_timeout": 1200.0}


def pod_body(run: GpuRun, token: str) -> dict:
    script = base64.b64encode(SERVER_SCRIPT.read_bytes()).decode("ascii")
    return {
        "name": f"svs-render-{run.id}", "image": pod_image(), "gpu": {"id": run.gpu_id, "count": 1}, "cloud": run.cloud.upper(), "disk": 40,
        "ports": ["8000/http"], "env": {"SVS_TOKEN": token, "SVS_SERVER_B64": script, "SVS_IDLE_MINUTES": "30"},
        "cmd": ["bash", "-c", "echo \"$SVS_SERVER_B64\" | base64 -d > /svs_server.py && python3 /svs_server.py"],
    }


async def run_pod(app, run_id: int, api, server_factory=PodServer) -> None:
    """백그라운드 작업. 무슨 일이 있어도 pod 를 지우고 확인한다."""
    db = app.state.db
    settings = app.state.settings
    pod_id = None
    cost_per_hr = None
    uptime = 0.0
    final_state, message = "failed", ""

    async def save(**fields):
        async with db.sessions() as session:
            run = await session.get(GpuRun, run_id)
            for k, v in fields.items():
                setattr(run, k, v)
            await session.commit()
            return run

    async def cancelled() -> bool:
        async with db.sessions() as session:
            return bool((await session.get(GpuRun, run_id)).cancel_requested)

    try:
        async with db.sessions() as session:
            run = await session.get(GpuRun, run_id)
            render = await session.get(Render, run.render_id)
            job = await session.get(CostJob, run.cost_job_id)
            approved = float(job.approved_total_cost or 0.0)
            package = app.state.storage.render_dir(render.id) / "cloud_package.zip"
            report = dict(render.report or {})
        if not package.is_file():
            raise RunPodError("cloud package file not found")
        token = secrets.token_urlsafe(24)
        pod = await api.create_pod(pod_body(run, token))
        pod_id = pod["id"]
        cost_per_hr = float(pod.get("cost") or 0.0)
        await save(pod_id=pod_id, state="starting", cost_per_hr=cost_per_hr, message="pod created")
        server = server_factory(pod_id, token)
        waited = 0.0
        while True:  # pod 와 서버가 뜰 때까지
            if await cancelled():
                raise asyncio.CancelledError("cancel requested")
            info = await api.get_pod(pod_id) or {}
            uptime = float((info.get("runtime") or {}).get("uptime") or uptime)
            cost_per_hr = float(info.get("cost") or cost_per_hr or 0.0)
            if info.get("status") == "RUNNING" and await server.status() is not None:
                break
            if info.get("status") in ("ERROR", "TERMINATED", "EXITED"):
                raise RunPodError(f"pod status {info.get('status')}")
            waited += POLL["start"]
            if waited > POLL["start_timeout"]:
                raise RunPodError("pod did not start in time")
            await asyncio.sleep(POLL["start"])
        await save(state="uploading", message="sending package")
        await server.upload(package.read_bytes())
        await save(state="rendering", frames_total=int(report.get("frames") or 0), message="rendering")
        while True:
            if await cancelled():
                raise asyncio.CancelledError("cancel requested")
            info = await api.get_pod(pod_id) or {}
            uptime = float((info.get("runtime") or {}).get("uptime") or uptime)
            spent = uptime / 3600 * (cost_per_hr or 0.0)
            if approved and spent > approved:
                raise RunPodError(f"approved GPU budget reached (${spent:.2f} > ${approved:.2f}); approve more to continue")
            state = await server.status() or {}
            await save(frames_done=int(state.get("done") or 0), uptime_seconds=uptime)
            if state.get("state") == "done":
                break
            if state.get("state") == "failed":
                raise RunPodError(f"render failed on the pod: {state.get('error')}")
            await asyncio.sleep(POLL["render"])
        await save(state="importing", message="bringing frames back")
        data = await server.frames()
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "frames.zip"
            archive.write_bytes(data)
            base = final.folder(settings.storage_dir, run.project_id)
            await asyncio.to_thread(final.import_frames, base, archive, render_id=run.render_id, report=report)
        final_state, message = "done", "frames imported"
    except asyncio.CancelledError:
        final_state, message = "cancelled", "cancelled by user"
    except Exception as exc:  # noqa: BLE001
        final_state, message = "failed", str(exc)[:380]
    finally:
        verified = False
        if pod_id:
            try:
                info = await api.get_pod(pod_id) or {}
                uptime = float((info.get("runtime") or {}).get("uptime") or uptime)
                await api.delete_pod(pod_id)
                after = await api.get_pod(pod_id)
                verified = after is None or after.get("status") == "TERMINATED"
            except Exception as exc:  # noqa: BLE001
                message = f"{message}; pod delete failed: {exc}"[:380]
        async with db.sessions() as session:
            job = await session.get(CostJob, (await session.get(GpuRun, run_id)).cost_job_id)
            if pod_id and cost_per_hr is not None:
                await cs.record(session, job, service="cloud_gpu_instance", provider="runpod", model=None,
                                amount_usd=uptime / 3600 * cost_per_hr, gpu_seconds=uptime, note=f"runpod pod {pod_id} uptime")
            if verified:
                job.gpu_stopped_at = datetime.now(timezone.utc)
                job.gpu_stop_note = "terminated and verified via RunPod API"
            await cs.finish(session, job, "completed" if final_state == "done" else ("cancelled" if final_state == "cancelled" else "failed"))
        await save(state=final_state, message=message if verified or not pod_id else f"{message}; POD NOT VERIFIED AS DELETED — check the RunPod console",
                   terminated_verified=verified, uptime_seconds=uptime, finished_at=datetime.now(timezone.utc))


def run_out(run: GpuRun) -> dict:
    return {k: getattr(run, k) for k in ("id", "project_id", "render_id", "cost_job_id", "provider", "gpu_id", "cloud", "pod_id", "state", "message",
                                          "frames_done", "frames_total", "cost_per_hr", "uptime_seconds", "terminated_verified", "created_at",
                                          "finished_at")} | {"cost_so_far": round((run.uptime_seconds or 0) / 3600 * (run.cost_per_hr or 0), 4)}

