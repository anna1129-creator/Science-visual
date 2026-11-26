"""AI 영상 · 이미지(Gemini, 가짜 클라이언트): 공식 계산식 요금, 제출처 규정 → 비용 승인 → 생성 → 저장 → 실제 비용, 같은 승인 두 번 금지."""

import base64
from types import SimpleNamespace

import pytest
from helpers import make_project

from app.genmedia import service as gm
from app.publication.policies import POLICY_VERSION


class FakeInteractions:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        kind = kwargs["response_format"]["type"]
        blob = SimpleNamespace(data=base64.b64encode(b"\x00\x00\x00 ftypisom fake" if kind == "video" else b"\x89PNG fake").decode())
        seconds = int(kwargs["response_format"].get("duration", "0s")[:-1] or 0)
        usage = SimpleNamespace(input_tokens=40, output_tokens=seconds * 5792) if kind == "video" else None
        return SimpleNamespace(output_video=blob if kind == "video" else None, output_image=blob if kind == "image" else None, usage=usage)


class FakeClient:
    def __init__(self):
        self.interactions = FakeInteractions()


def test_official_price_formulas():
    v = gm.video_cost(10, "720p", "x" * 100)
    assert v["output_tokens"] == 57_920 and v["usd"] == pytest.approx(57_920 / 1e6 * 12 + 250 / 1e6 * 1.5, abs=1e-4)  # 약 $0.70 / 10 초
    assert gm.video_cost(15, "4k", "")["output_tokens"] == 15 * 17_376
    assert gm.image_cost("2K", "")["usd"] == pytest.approx(0.101, abs=1e-4)


async def _allow(client, project_id: int, feature: str) -> None:
    current = (await client.get(f"/projects/{project_id}")).json()
    scene = current["scene"]
    scene["publication"] = {"venue": None, "custom": None, "approvals": [
        {"feature": feature, "venue": None, "level": "unknown", "policy": POLICY_VERSION, "approved_at": "2026-11-26T10:00:00Z", "checked_rules": True}]}
    res = await client.put(f"/projects/{project_id}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert res.status_code == 200, res.text


@pytest.mark.asyncio
async def test_video_needs_venue_rule_and_cost_approval(client, app):
    fake = FakeClient()
    app.state.genmedia_client = fake
    project = await make_project(client, "AI clip")
    body = {"kind": "video", "prompt": "slow drifting blue light particles in dark space", "seconds": 6, "resolution": "720p"}
    est = (await client.post(f"/projects/{project['id']}/genmedia/estimate", json=body)).json()
    assert est["model"] == "gemini-omni-1.2-flash" and est["cost"]["output_tokens"] == 6 * 5792
    job = est["cost_job"]
    assert job["items"][0]["service"] == "video_api" and "aistudio.google.com" in job["items"][0]["price_source"]
    blocked = await client.post(f"/projects/{project['id']}/genmedia/generate", json={**body, "cost_job_id": job["id"]})
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "publication_not_confirmed"
    await _allow(client, project["id"], "ai_video")
    unapproved = await client.post(f"/projects/{project['id']}/genmedia/generate", json={**body, "cost_job_id": job["id"]})
    assert unapproved.status_code == 402 and fake.interactions.calls == []  # 비용 승인 전에는 부르지 않음
    await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    changed = await client.post(f"/projects/{project['id']}/genmedia/generate", json={**body, "seconds": 12, "cost_job_id": job["id"]})
    assert changed.status_code == 409 and changed.json()["detail"]["code"] == "cost_spec_changed"  # 승인한 사양과 다르면 안 됨
    done = await client.post(f"/projects/{project['id']}/genmedia/generate", json={**body, "cost_job_id": job["id"]})
    assert done.status_code == 200, done.text
    info = done.json()
    assert info["ai_generated"] and info["watermark"].startswith("SynthID") and info["cost_usd"] == pytest.approx(6 * 5792 / 1e6 * 12 + 40 / 1e6 * 1.5, abs=1e-4)
    call = fake.interactions.calls[0]
    assert call["model"] == "gemini-omni-1.2-flash" and call["response_format"] == {"type": "video", "duration": "6s", "resolution": "720p", "aspect_ratio": "16:9"}
    assert "not a scientific structure" in call["input"]  # 과학 구조는 AI 로 만들지 않음
    again = await client.post(f"/projects/{project['id']}/genmedia/generate", json={**body, "cost_job_id": job["id"]})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "cost_job_already_used"
    items = (await client.get(f"/projects/{project['id']}/genmedia")).json()
    assert len(items) == 1 and items[0]["kind"] == "video"
    file = await client.get(f"/projects/{project['id']}/genmedia/{items[0]['id']}/file")
    assert file.status_code == 200 and file.headers["content-type"] == "video/mp4"
    summary = (await client.get("/costs/summary")).json()
    assert summary["ai_api_total"] == pytest.approx(info["cost_usd"], abs=1e-4)


@pytest.mark.asyncio
async def test_image_and_prohibited_venue(client, app):
    app.state.genmedia_client = FakeClient()
    project = await make_project(client, "AI image")
    current = (await client.get(f"/projects/{project['id']}")).json()
    scene = current["scene"]
    scene["publication"] = {"venue": "nature_portfolio", "custom": None, "approvals": []}  # AI 그림 금지 제출처
    await client.put(f"/projects/{project['id']}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    body = {"kind": "image", "prompt": "abstract dark blue gradient background", "size": "2K"}
    est = (await client.post(f"/projects/{project['id']}/genmedia/estimate", json=body)).json()
    assert est["publication"]["level"] == "prohibited" and est["cost"]["usd"] == pytest.approx(0.101, abs=1e-3)
    job = est["cost_job"]
    await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    res = await client.post(f"/projects/{project['id']}/genmedia/generate", json={**body, "cost_job_id": job["id"]})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "publication_not_confirmed"  # 금지 제출처는 잠김


@pytest.mark.asyncio
async def test_status_reports_shutdowns(client):
    body = (await client.get("/genmedia/status")).json()
    assert body["video_model"] == "gemini-omni-1.2-flash" and body["upscale"] is None


def test_real_client_uses_v1beta(monkeypatch):
    """Omni 영상 모델은 v1beta 에만 있다 — 실제 클라이언트는 그 주소로 만든다."""
    from types import SimpleNamespace

    from google import genai

    from app.genmedia import router as gm_router

    seen = {}

    class Fake:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(genai, "Client", Fake)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    gm_router._client(request)
    assert seen["http_options"] == {"api_version": "v1beta"}
