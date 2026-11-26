"""Claude 작업(가짜 클라이언트): 내레이션 · 정확성 검토(인용 대조) · 품질 검토(최종 프레임) · 그림 분석 — 모두 견적 → 승인 → 실행 → 토큰 기록."""

import io
import json

import pytest
from helpers import make_project
from PIL import Image
from test_papers import PAGE1, PAGE2, FakeClient, _approve, make_pdf

from app.final import service as final


async def _flow(client, project_id: int, task: str, payload: dict, files: dict | None = None) -> dict:
    data = {"payload": json.dumps(payload)}
    est = await client.post(f"/projects/{project_id}/ai/{task}/estimate", data=data, files=files or {})
    assert est.status_code == 200, est.text
    job = est.json()["cost_job"]
    assert job["kind"] == f"claude_{task}" and job["items"][0]["output_is_upper_bound"]
    blocked = await client.post(f"/projects/{project_id}/ai/{task}/run", data=data, files=files or {})
    assert blocked.status_code == 402  # 승인 전에는 실행 안 함
    await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    res = await client.post(f"/projects/{project_id}/ai/{task}/run", data={**data, "cost_job_id": str(job["id"])}, files=files or {})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["cost_job"]["job_status"] == "completed" and out["cost_job"]["actual_input_tokens"] == 12000
    return out


@pytest.mark.asyncio
async def test_narration(client, app):
    app.state.paper_client = FakeClient({"lines": [{"shot": 1, "text": "A gold helicoid with chiral gaps."}]})
    project = await make_project(client, "Narration")
    await _approve(client, project["id"])
    out = await _flow(client, project["id"], "narration", {"shots": [{"title": "Au helicoid"}]})
    assert out["lines"][0]["shot"] == 1


@pytest.mark.asyncio
async def test_accuracy_check_verifies_quotes(client, app):
    payload = {"verdict": "minor_issues", "issues": [
        {"target": "edge", "problem": "edge is 190 nm in the paper", "severity": "medium", "suggestion": "use 190", "page": 1,
         "quote": "The helicoids have an edge length of 190 nm"},
        {"target": "shell", "problem": "made up", "severity": "low", "suggestion": "", "page": 2, "quote": "The shell is 999 nm thick"}]}
    app.state.paper_client = FakeClient(payload)
    project = await make_project(client, "Accuracy")
    await _approve(client, project["id"])
    files = {"file": ("p.pdf", make_pdf([PAGE1, PAGE2]), "application/pdf")}
    out = await _flow(client, project["id"], "accuracy_check", {"storyboard": {"edge": 150}}, files)
    assert [(i["verified"], i["verified_page"]) for i in out["issues"]] == [(True, 1), (False, None)]


@pytest.mark.asyncio
async def test_quality_review_uses_final_frames(client, app):
    app.state.paper_client = FakeClient({"overall": "ok", "items": [{"frame": 1, "category": "noise", "problem": "grain", "suggestion": "more samples"}]})
    project = await make_project(client, "Review")
    await _approve(client, project["id"])
    none = await client.post(f"/projects/{project['id']}/ai/quality_review/estimate", data={"payload": "{}"})
    assert none.status_code == 409 and none.json()["detail"]["code"] == "ai_no_frames"
    frames = final.folder(app.state.settings.storage_dir, project["id"]) / "frames"
    frames.mkdir(parents=True)
    for i in range(10):
        Image.new("RGB", (64, 36), (i * 20, 0, 0)).save(frames / f"frame_{i:06d}.png")
    out = await _flow(client, project["id"], "quality_review", {})
    assert out["items"][0]["category"] == "noise"
    sent = app.state.paper_client.messages.calls[-1]["messages"][0]["content"]
    assert sum(1 for c in sent if c["type"] == "image") == 6  # 고르게 6장


@pytest.mark.asyncio
async def test_figure_analysis_needs_image(client, app):
    app.state.paper_client = FakeClient({"description": "TEM", "measurements": [{"name": "edge", "value": 190, "unit": "nm", "uncertainty": "±10 nm", "method": "scale bar"}]})
    project = await make_project(client, "Figure")
    await _approve(client, project["id"])
    missing = await client.post(f"/projects/{project['id']}/ai/figure_analysis/estimate", data={"payload": "{}"})
    assert missing.status_code == 422 and missing.json()["detail"]["code"] == "ai_needs_image"
    img = io.BytesIO()
    Image.new("RGB", (64, 64)).save(img, "PNG")
    out = await _flow(client, project["id"], "figure_analysis", {"question": "edge length"}, {"image": ("fig.png", img.getvalue(), "image/png")})
    assert out["measurements"][0]["value"] == 190
    unknown = await client.post(f"/projects/{project['id']}/ai/blender_code/estimate", data={"payload": "{}"})
    assert unknown.status_code == 404  # 코드 만들기는 하지 않음
