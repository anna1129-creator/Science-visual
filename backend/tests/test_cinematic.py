"""시네마틱 AI 영상(가짜 Gemini): 장면 계획 · 견적 · 규정 · 승인 · 토막마다 비용 기록 · 이어 붙이기. 실제 API 는 부르지 않는다."""

import asyncio
import base64
import io
import json
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image

from app.cinematic import service as cine
from app.genmedia import service as gm
from app.publication.policies import POLICY_VERSION
from app.render.models import Render
from app.storyboard.examples import EXAMPLES
from app.storyboard.schema import Storyboard


def tiny_mp4(seconds: int = 1) -> bytes:
    from app.render.pipeline import _ffmpeg

    done = subprocess.run([_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=320x180:rate=24:duration={seconds}", "-pix_fmt", "yuv420p",
                           "-f", "mp4", "-movflags", "frag_keyframe+empty_moov", "pipe:1"], capture_output=True, check=True)
    return done.stdout


class FakeOmni:
    def __init__(self):
        self.calls = []
        self.video = base64.b64encode(tiny_mp4()).decode("ascii")
        self.interactions = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        seconds = int(kwargs["response_format"]["duration"].rstrip("s"))
        usage = SimpleNamespace(output_tokens=seconds * gm.VIDEO_TOKENS_PER_SECOND[kwargs["response_format"]["resolution"]], input_tokens=900)
        return SimpleNamespace(output_video=SimpleNamespace(data=self.video), usage=usage)


def test_plan_clamps_and_describes_each_shot():
    sb = Storyboard.model_validate(EXAMPLES["ha2024_silica_mould"])
    clips = cine.plan(sb)
    assert len(clips) == len(sb.shots)
    assert all(cine.MIN_SECONDS <= c["seconds"] <= cine.MAX_SECONDS for c in clips)
    assert cine.clip_seconds(1.2) == 3 and cine.clip_seconds(40) == 15
    grow = next(c for c, s in zip(clips, sb.shots) if s.kind == "grow_fill")
    assert "seed" in grow["prompt"] and "Do not add text" in grow["prompt"]
    cost = cine.total_cost(clips, "1080p")
    assert cost["output_tokens"] == cost["seconds"] * 8688
    assert cost["usd"] == pytest.approx(cost["output_tokens"] / 1e6 * 12 + cost["input_tokens"] / 1e6 * 1.5, abs=1e-3)


async def _storyboard_project(client) -> tuple[int, int]:
    res = await client.post("/storyboard/project", json={"storyboard": EXAMPLES["ha2024_silica_mould"]})
    assert res.status_code == 201, res.text
    pid = res.json()["project_id"]
    current = (await client.get(f"/projects/{pid}")).json()
    scene = current["scene"]
    scene["publication"] = {"venue": None, "custom": None, "approvals": [
        {"feature": "ai_video", "venue": None, "level": "unknown", "policy": POLICY_VERSION, "approved_at": "2026-11-26T10:00:00Z",
         "read": True, "checked_rules": True}]}
    ok = await client.put(f"/projects/{pid}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert ok.status_code == 200, ok.text
    return pid, len(EXAMPLES["ha2024_silica_mould"]["shots"])


async def _stills(app, pid: int, count: int) -> list[int]:
    ids = []
    async with app.state.db.sessions() as session:
        for _ in range(count):
            render = Render(project_id=pid, status="ready", settings={"still": True}, outputs=[])
            session.add(render)
            await session.flush()
            ids.append(render.id)
        await session.commit()
    for render_id in ids:
        folder = app.state.storage.render_dir(render_id)
        folder.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        Image.new("RGB", (64, 36), (20, 40, 80)).save(buf, "PNG")
        (folder / "image.png").write_bytes(buf.getvalue())
    return ids


@pytest.mark.asyncio
async def test_cinematic_flow_records_cost_per_clip_and_assembles(client, app):
    fake = FakeOmni()
    app.state.genmedia_client = fake
    pid, shots = await _storyboard_project(client)
    est = await client.post(f"/projects/{pid}/cinematic/estimate", json={"resolution": "720p"})  # 저장된 줄거리를 씀
    assert est.status_code == 200, est.text
    body = est.json()
    job = body["cost_job"]
    assert len(body["clips"]) == shots and job["kind"] == "ai_cinematic" and fake.calls == []  # 견적은 돈이 들지 않음
    stills = await _stills(app, pid, shots)
    blocked = await client.post(f"/projects/{pid}/cinematic/run", json={"resolution": "720p", "cost_job_id": job["id"], "stills": stills})
    assert blocked.status_code == 402  # 승인 전에는 안 만듦
    await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    wrong = await client.post(f"/projects/{pid}/cinematic/run", json={"resolution": "720p", "cost_job_id": job["id"], "stills": stills[:1]})
    assert wrong.status_code == 422 and wrong.json()["detail"]["code"] == "cinematic_stills_mismatch"
    res = await client.post(f"/projects/{pid}/cinematic/run", json={"resolution": "720p", "cost_job_id": job["id"], "stills": stills})
    assert res.status_code == 202, res.text
    await asyncio.gather(*list(app.state.cinematic_tasks))
    run = (await client.get(f"/projects/{pid}/cinematic/runs")).json()[0]
    assert run["state"] == "done", run["message"]
    assert run["done"] == shots and run["media_id"]
    first = fake.calls[0]
    assert first["model"] == gm.VIDEO_MODEL and first["input"][0]["type"] == "image" and first["response_format"]["aspect_ratio"] == "16:9"
    video = await client.get(f"/projects/{pid}/genmedia/{run['media_id']}/file")
    assert video.status_code == 200 and len(video.content) > 1000
    meta = next(m for m in (await client.get(f"/projects/{pid}/genmedia")).json() if m["id"] == run["media_id"])
    assert meta["cinematic"] is True and meta["ai_generated"] is True
    done = (await client.get(f"/costs/jobs/{job['id']}")).json()
    assert done["job_status"] == "completed"
    expected = sum(c["seconds"] for c in body["clips"]) * 5792 / 1e6 * 12 + shots * 900 / 1e6 * 1.5
    assert done["actual_total_cost"] == pytest.approx(expected, abs=1e-3)


@pytest.mark.asyncio
async def test_cinematic_needs_policy_and_storyboard(client, app):
    app.state.genmedia_client = FakeOmni()
    res = await client.post("/projects", json={"name": "No storyboard"})
    pid = res.json()["id"]
    missing = await client.post(f"/projects/{pid}/cinematic/estimate", json={})
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "cinematic_no_storyboard"
    made = await client.post("/storyboard/project", json={"storyboard": EXAMPLES["ha2024_silica_mould"]})
    pid = made.json()["project_id"]
    est = (await client.post(f"/projects/{pid}/cinematic/estimate", json={"resolution": "720p"})).json()
    await client.post(f"/costs/jobs/{est['cost_job']['id']}/approve", json={"spec_hash": est["cost_job"]["spec_hash"]})
    stills = await _stills(app, pid, len(est["clips"]))
    res = await client.post(f"/projects/{pid}/cinematic/run", json={"resolution": "720p", "cost_job_id": est["cost_job"]["id"], "stills": stills})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "publication_not_confirmed"
    assert json.loads(json.dumps(est["publication"]))["feature"] == "ai_video"
