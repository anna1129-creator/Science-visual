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
from app.storyboard.schema import PALETTES, Storyboard, palette_of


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
    assert cine.clip_seconds(1.2) == 6 and cine.clip_seconds(40) == 15  # 카메라가 움직일 시간: 최소 6초
    grow = next(c for c, s in zip(clips, sb.shots) if s.kind == "grow_fill")
    assert "seed" in grow["prompt"] and "No on-screen text" in grow["prompt"] and "Camera:" in grow["prompt"]
    assert cine.AI_ROLE in grow["prompt"] and "matches the reference image" in grow["prompt"]  # AI 만 할 수 있는 것 + 짧은 금지 목록
    assert "silica" not in " ".join(cine.ACTION.values()).lower()  # 특정 논문 · 재료 묘사 없음(과적합 방지)
    moves = [c["move"] for c in clips]
    assert all(a != b for a, b in zip(moves, moves[1:]))  # 이웃 장면은 다른 카메라 움직임
    custom = cine.plan(sb, ["my own prompt"] + [""] * (len(sb.shots) - 1))
    assert custom[0]["prompt"] == "my own prompt" and custom[0]["edited"] and not custom[1]["edited"]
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


@pytest.mark.asyncio
async def test_reassemble_free_and_regenerate_one_scene(client, app):
    fake = FakeOmni()
    app.state.genmedia_client = fake
    pid, shots = await _storyboard_project(client)
    est = (await client.post(f"/projects/{pid}/cinematic/estimate", json={"resolution": "720p"})).json()
    job = est["cost_job"]
    await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    stills = await _stills(app, pid, shots)
    run = (await client.post(f"/projects/{pid}/cinematic/run", json={"resolution": "720p", "cost_job_id": job["id"], "stills": stills,
                                                                      "options": {"label": True, "titles": True, "transition": "fade"}})).json()
    await asyncio.gather(*list(app.state.cinematic_tasks))
    first = (await client.get(f"/projects/{pid}/cinematic/runs")).json()[0]
    assert first["state"] == "done" and all(c["ready"] for c in first["clips"])
    calls = len(fake.calls)
    again = await client.post(f"/projects/{pid}/cinematic/runs/{run['id']}/assemble", json={"label": False, "titles": False, "transition": "cut"})
    assert again.status_code == 202
    await asyncio.gather(*list(app.state.cinematic_tasks))
    second = (await client.get(f"/projects/{pid}/cinematic/runs")).json()[0]
    assert second["state"] == "done" and second["media_id"] != first["media_id"] and second["options"]["label"] is False
    assert len(fake.calls) == calls  # 다시 이어 붙이기는 AI 를 부르지 않음(무료)
    one = (await client.post(f"/projects/{pid}/cinematic/runs/{run['id']}/clips/2/estimate", json={"prompt": "Camera: slow orbit."})).json()
    assert one["clip"]["edited"] and one["cost"]["output_tokens"] == one["clip"]["seconds"] * 5792
    blocked = await client.post(f"/projects/{pid}/cinematic/runs/{run['id']}/clips/2/regenerate", json={"prompt": "Camera: slow orbit.", "cost_job_id": None})
    assert blocked.status_code == 402
    await client.post(f"/costs/jobs/{one['cost_job']['id']}/approve", json={"spec_hash": one["cost_job"]["spec_hash"]})
    res = await client.post(f"/projects/{pid}/cinematic/runs/{run['id']}/clips/2/regenerate",
                            json={"prompt": "Camera: slow orbit.", "cost_job_id": one["cost_job"]["id"]})
    assert res.status_code == 202, res.text
    await asyncio.gather(*list(app.state.cinematic_tasks))
    third = (await client.get(f"/projects/{pid}/cinematic/runs")).json()[0]
    assert third["state"] == "done" and third["clips"][2]["prompt"] == "Camera: slow orbit." and len(fake.calls) == calls + 1
    assert fake.calls[-1]["input"][1]["text"] == "Camera: slow orbit."


@pytest.mark.asyncio
async def test_reference_render_is_still_only_and_skips_policy(client, app):
    """AI 참고 그림 렌더: 잡음 제거를 써도 제출처 확인을 묻지 않고, 영상(여러 장)은 거부."""
    pid, _ = await _storyboard_project(client)
    base = {"resolution": "custom", "width": 64, "height": 36, "output": "png", "samples": 4, "denoise": True, "engine": "cycles",
            "target": "cloud_package", "profile": "custom", "purpose": "ai_reference"}
    moving = await client.post(f"/projects/{pid}/renders", json={"settings": {**base, "still": False}})
    assert moving.status_code == 422 and moving.json()["detail"]["code"] == "render_reference_still_only"
    still = await client.post(f"/projects/{pid}/renders", json={"settings": {**base, "still": True, "time": 1.0}})
    assert still.status_code == 202, still.text  # ai_processing 확인 없이 받아 줌


def test_prompt_uses_palette_scale_and_drops_figure_numbers():
    raw = json.loads(json.dumps(EXAMPLES["ha2024_silica_mould"]))
    raw["palette"] = "doc_slate"
    raw["shots"][0]["subtitle"] = "Seeds grow (Figure 2c) in 1 h"
    sb = Storyboard.model_validate(raw)
    clips = cine.plan(sb)
    first = clips[0]["prompt"]
    assert cine.PALETTE["doc_slate"] in first and "Figure" not in first and "Seeds grow in 1 h" in first
    assert clips[0]["move"] == "scale_journey" and [c["move"] for c in clips].count("scale_journey") == 1
    assert ("Scale: the particle is about" in first) == bool(cine.scale_line(sb))
    raw.pop("palette")
    assert palette_of(Storyboard.model_validate(raw)) == palette_of(Storyboard.model_validate(raw)) in PALETTES  # 없으면 제목으로 늘 같은 틀


@pytest.mark.asyncio
async def test_cinematic_locked_when_venue_chosen(client, app):
    """제출처를 고르면 AI 연출 영상(SynthID · 보이는 AI 표시)을 견적 · 생성 · 다시 잇기 모두 막는다."""
    fake = FakeOmni()
    app.state.genmedia_client = fake
    pid, shots = await _storyboard_project(client)
    current = (await client.get(f"/projects/{pid}")).json()
    scene = {**current["scene"], "publication": {"venue": "nature_portfolio", "custom": None, "approvals": []}}
    ok = await client.put(f"/projects/{pid}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert ok.status_code == 200, ok.text
    est = await client.post(f"/projects/{pid}/cinematic/estimate", json={"resolution": "720p"})
    assert est.status_code == 409 and est.json()["detail"]["code"] == "ai_locked_by_venue"
    run = await client.post(f"/projects/{pid}/cinematic/run", json={"resolution": "720p", "cost_job_id": 1, "stills": await _stills(app, pid, shots)})
    assert run.status_code == 409 and run.json()["detail"]["code"] == "ai_locked_by_venue"
    again = await client.post(f"/projects/{pid}/cinematic/runs/x/assemble", json={})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "ai_locked_by_venue"
