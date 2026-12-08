"""Gemini 갈래(가짜 클라이언트): 공급자 고르기, 논문 읽기 견적 · 실행(같은 인용 대조 · Gemini 단가), Claude 작업, 스키마 정리."""

import json
from types import SimpleNamespace

import pytest
from helpers import make_project
from test_papers import PAGE1, PAGE2, PAYLOAD, _approve, make_pdf

from app.llm import google_text
from app.llm import provider as llm_provider


class FakeGemini:
    def __init__(self, payload, count_fails=False):
        self.payload, self.calls, self.count_fails = payload, [], count_fails
        self.interactions = SimpleNamespace(create=self._create)
        self.models = SimpleNamespace(count_tokens=self._count)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        usage = SimpleNamespace(total_input_tokens=12000, total_output_tokens=2000, total_thought_tokens=1000)
        return SimpleNamespace(output_text=json.dumps(self.payload), usage=usage)

    def _count(self, **kwargs):
        if self.count_fails:
            raise RuntimeError("count not available")
        return SimpleNamespace(total_tokens=12000)


@pytest.fixture
def gemini(app, monkeypatch):
    monkeypatch.setenv("SVS_LLM_PROVIDER", "google")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    fake = FakeGemini(PAYLOAD)
    app.state.google_text_client = fake
    return fake


def test_provider_auto_choice(monkeypatch):
    for name in ("SVS_LLM_PROVIDER", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY", "SVS_GOOGLE_TEXT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    assert llm_provider.current("claude-opus-5-5") == ("anthropic", "claude-opus-5-5")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert llm_provider.current("claude-opus-5-5") == ("google", "gemini-4-hydrogen")  # Gemini 키만 있으면 Gemini
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert llm_provider.current("claude-opus-5-5")[0] == "anthropic"
    monkeypatch.setenv("SVS_LLM_PROVIDER", "google")
    assert llm_provider.current("claude-opus-5-5")[0] == "google"  # 정해 두면 그대로


def test_schema_cleaning_turns_nullable_anyof_into_type_list():
    schema = {"type": "object", "properties": {"v": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                                               "k": {"anyOf": [{"type": "string", "enum": ["a", "b"]}, {"type": "null"}]}}}
    out = google_text.clean_schema(schema)
    assert out["properties"]["v"] == {"type": ["number", "null"]}
    assert out["properties"]["k"] == {"type": ["string", "null"], "enum": ["a", "b", None]}
    assert "anyOf" in schema["properties"]["v"]  # 원본은 그대로
    assert google_text.parse('note {"a": 1} end') == {"a": 1}


@pytest.mark.asyncio
async def test_status_reports_google(client, gemini):
    body = (await client.get("/papers/status")).json()
    assert body == {"key_configured": True, "provider": "google", "model": "gemini-4-hydrogen", "priced": True}


@pytest.mark.asyncio
async def test_paper_extract_with_gemini(client, app, gemini):
    project = await make_project(client, "Gemini paper")
    await _approve(client, project["id"])
    files = {"file": ("p.pdf", make_pdf([PAGE1, PAGE2]), "application/pdf")}
    est = (await client.post(f"/projects/{project['id']}/papers/estimate", files=files)).json()
    job = est["cost_job"]
    item = job["items"][0]
    assert item["provider"] == "google" and item["model"] == "gemini-4-hydrogen" and not item["output_is_upper_bound"]
    assert item["price_source"].startswith("Gemini API pricing")
    await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    res = await client.post(f"/projects/{project['id']}/papers/extract", files=files, data={"cost_job_id": str(job["id"])})
    assert res.status_code == 200, res.text
    body = res.json()
    verified = {v["field"]: v["verified"] for v in body["values"]}
    assert verified == {"edge": True, "shell_thickness": True, "gap_depth": False}  # Claude 와 같은 인용 대조
    cost = 12000 / 1e6 * 1.5 + 3000 / 1e6 * 7.5  # 생각 토큰도 출력 요금
    assert body["cost_job"]["actual_total_cost"] == pytest.approx(cost, abs=1e-4)
    assert body["cost_job"]["actual_output_tokens"] == 3000
    call = gemini.calls[-1]
    assert call["model"] == "gemini-4-hydrogen" and call["input"][0]["type"] == "document"
    assert call["response_format"]["mime_type"] == "application/json"
    assert "anyOf" not in json.dumps(call["response_format"]["schema"])


@pytest.mark.asyncio
async def test_estimate_falls_back_when_counting_fails(client, app, gemini):
    app.state.google_text_client = FakeGemini(PAYLOAD, count_fails=True)
    project = await make_project(client, "Gemini estimate")
    files = {"file": ("p.pdf", make_pdf([PAGE1, PAGE2]), "application/pdf")}
    est = (await client.post(f"/projects/{project['id']}/papers/estimate", files=files)).json()
    assert est["input_tokens"] >= 2 * google_text.TOKENS_PER_PAGE_MAX  # 쪽당 최대로 넉넉히


@pytest.mark.asyncio
async def test_ai_task_with_gemini(client, app, gemini):
    app.state.google_text_client = FakeGemini({"lines": [{"shot": 1, "text": "A gold helicoid."}]})
    project = await make_project(client, "Gemini narration")
    await _approve(client, project["id"])
    data = {"payload": json.dumps({"shots": [{"title": "Au"}]})}
    est = (await client.post(f"/projects/{project['id']}/ai/narration/estimate", data=data)).json()
    job = est["cost_job"]
    assert job["items"][0]["provider"] == "google"
    await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    res = await client.post(f"/projects/{project['id']}/ai/narration/run", data={**data, "cost_job_id": str(job["id"])})
    assert res.status_code == 200, res.text
    assert res.json()["lines"][0]["text"] == "A gold helicoid."


@pytest.mark.asyncio
async def test_estimate_adds_pdf_text_and_schema_that_count_tokens_leaves_out(client, gemini):
    # 2026-12-08: count_tokens 는 PDF 쪽(560/쪽)만 세서 실제의 1/3~1/4 로 나왔다 → PDF 글자 · 스키마를 글자 수 / 3 으로 더함
    from app.papers import extract, quotes

    project = await make_project(client, "Gemini count")
    pdf = make_pdf([PAGE1, PAGE2])
    est = (await client.post(f"/projects/{project['id']}/papers/estimate", files={"file": ("p.pdf", pdf, "application/pdf")})).json()
    chars = sum(len(t) for t in quotes.page_texts(pdf)) + len(json.dumps(extract.SCHEMA))
    assert est["input_tokens"] == 12000 + chars // google_text.CHARS_PER_TOKEN_MIN
