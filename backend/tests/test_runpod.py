"""RunPod 자동 렌더(가짜 API · 가짜 pod 서버): 공식 목록 가격 견적 → 승인 → 최종 꾸러미 → pod → 프레임 가져오기 → pod 지움 확인 → 비용."""

import asyncio
import dataclasses
import io
import json
import zipfile

import pytest
from PIL import Image

from app.gpu import orchestrator
from app.storyboard.examples import EXAMPLES
from app.storyboard.schema import Storyboard

GPU = "NVIDIA GeForce RTX 4090"


class FakeApi:
    def __init__(self, uptime_step=60.0):
        self.pods = {}
        self.deleted = []
        self.created = []
        self.step = uptime_step

    async def gpus(self):
        return [{"id": GPU, "name": "RTX 4090", "memory": 24, "price": {"secure": 0.89, "community": 0.34}}]

    async def create_pod(self, body):
        self.created.append(body)
        self.pods["pod1"] = {"id": "pod1", "status": "RUNNING", "cost": 0.89, "runtime": {"uptime": 0}}
        return dict(self.pods["pod1"])

    async def get_pod(self, pod_id):
        pod = self.pods.get(pod_id)
        if pod is None:
            return None
        pod["runtime"]["uptime"] += self.step
        return json.loads(json.dumps(pod))

    async def delete_pod(self, pod_id):
        self.deleted.append(pod_id)
        self.pods.pop(pod_id, None)


class FakeServer:
    FRAMES = 4

    def __init__(self, pod_id, token):
        self.token = token
        self.state = "waiting"

    async def status(self):
        if self.state == "rendering":
            self.state = "done"
            return {"state": "rendering", "done": 2, "total": self.FRAMES}
        return {"state": self.state, "done": self.FRAMES if self.state == "done" else 0, "total": self.FRAMES}

    async def upload(self, data):
        assert data[:2] == b"PK"
        self.state = "rendering"

    async def frames(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for i in range(FakeServer.FRAMES):
                img = io.BytesIO()
                Image.new("RGB", (32, 18)).save(img, "PNG")
                zf.writestr(f"frames/frame_{i:05d}.png", img.getvalue())
            zf.writestr("frames/worker_report.json", json.dumps({"started_at": "x", "gpu_seconds": 999.0}))
        return buf.getvalue()


async def _setup(client, app, api, spf=60.0):
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    app.state.runpod_api = api
    app.state.pod_server_factory = FakeServer
    orchestrator.POLL.update(start=0.0, render=0.0, start_timeout=5.0)
    board = Storyboard.model_validate(EXAMPLES["kuzyk2012_helix"]).model_dump()
    pid = (await client.post("/storyboard/project", json={"storyboard": board})).json()["project_id"]
    est = await client.post(f"/projects/{pid}/gpu/runpod/estimate", json={"gpu_id": GPU, "cloud": "secure", "frames": 4, "seconds_per_frame": spf,
                                                                          "settings_key": "k"})
    assert est.status_code == 200, est.text
    job = est.json()
    assert job["items"][0]["usd_per_hour"] == 0.89 and job["items"][0]["price_source"].startswith("RunPod catalog API")
    assert (await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})).status_code == 200
    settings = {"target": "cloud_package", "output": "png", "profile": "final", "resolution": "custom", "width": 32, "height": 18, "fps": 2,
                "duration": 2.0, "cost_job_id": job["id"]}
    res = await client.post(f"/projects/{pid}/renders", json={"settings": settings})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    return pid, job, res.json()["render"]["id"]


async def _wait(app):
    await asyncio.gather(*list(getattr(app.state, "gpu_tasks", set())))


@pytest.mark.asyncio
async def test_runpod_run_imports_frames_deletes_pod_and_records_cost(client, app):
    api = FakeApi()
    pid, job, render_id = await _setup(client, app, api)
    run = await client.post(f"/projects/{pid}/gpu/runpod/run", json={"render_id": render_id})
    assert run.status_code == 202, run.text
    await _wait(app)
    out = (await client.get(f"/gpu/runs/{run.json()['id']}")).json()
    assert out["state"] == "done", out["message"]
    assert out["terminated_verified"] is True and api.deleted == ["pod1"]
    body = api.created[0]
    assert body["gpu"] == {"id": GPU, "count": 1} and body["ports"] == ["8000/http"] and "RUNPOD_API_KEY" not in json.dumps(body)
    final = (await client.get(f"/projects/{pid}/final")).json()
    assert final["count"] == 4 and final["missing"] == [[4, 17]]  # 2 초만 그렸으니 나머지는 빠짐으로 보임
    cost = (await client.get(f"/costs/jobs/{job['id']}")).json()
    assert cost["job_status"] == "completed" and cost["gpu_stopped_at"] and "verified via RunPod API" in cost["gpu_stop_note"]
    assert cost["actual_total_cost"] == pytest.approx(out["uptime_seconds"] / 3600 * 0.89, abs=1e-4)
    # 같은 zip 을 손으로 다시 넣어도 작업 보고서 시간으로 또 기록하지 않음(중복 합산 없음)
    again = await client.post(f"/projects/{pid}/gpu/runpod/run", json={"render_id": render_id})
    assert again.status_code == 402  # 승인은 이미 쓰임(끝난 작업)


@pytest.mark.asyncio
async def test_runpod_stops_when_approved_budget_is_reached(client, app):
    api = FakeApi(uptime_step=3600.0)  # 확인할 때마다 한 시간씩 → 승인 금액을 곧 넘음
    pid, job, render_id = await _setup(client, app, api, spf=1.0)
    run = await client.post(f"/projects/{pid}/gpu/runpod/run", json={"render_id": render_id})
    await _wait(app)
    out = (await client.get(f"/gpu/runs/{run.json()['id']}")).json()
    assert out["state"] == "failed" and "approved GPU budget reached" in out["message"]
    assert out["terminated_verified"] is True and api.deleted == ["pod1"]  # 넘으면 바로 지움
    cost = (await client.get(f"/costs/jobs/{job['id']}")).json()
    assert cost["job_status"] == "failed" and cost["actual_total_cost"] > 0  # 이미 쓴 시간은 남음


@pytest.mark.asyncio
async def test_runpod_needs_key_and_known_price(client, app, monkeypatch):
    monkeypatch.delenv("RUNPOD_API_KEY", raising=False)
    app.state.runpod_api = None
    res = await client.get("/gpu/runpod/gpus")
    assert res.status_code == 400 and res.json()["detail"]["code"] == "runpod_key_missing"
    app.state.runpod_api = FakeApi()
    unknown = await client.post("/projects/1/gpu/runpod/estimate", json={"gpu_id": "NO SUCH GPU", "cloud": "secure", "frames": 1,
                                                                         "seconds_per_frame": 1, "settings_key": "k"})
    assert unknown.status_code == 409 and unknown.json()["detail"]["code"] == "cost_price_unknown"


def test_pod_image_can_be_overridden(monkeypatch):
    from app.gpu import runpod

    monkeypatch.delenv("SVS_POD_IMAGE", raising=False)
    assert runpod.pod_image() == runpod.POD_IMAGE
    monkeypatch.setenv("SVS_POD_IMAGE", "example/svs-pod:1")
    assert runpod.pod_image() == "example/svs-pod:1"
