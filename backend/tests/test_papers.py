"""논문 PDF 읽기: 인용 대조, 견적, 제출처 규정 확인, 가짜 Claude 로 값 뽑기, 보낸 기록. 실제 API 는 부르지 않는다."""

import io
import json
from types import SimpleNamespace

import matplotlib
import pytest
from helpers import make_project

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

from app.papers import extract as paper_extract  # noqa: E402
from app.papers import quotes  # noqa: E402
from app.publication.policies import POLICY_VERSION  # noqa: E402

PAGE1 = "Chiral silica mold. The helicoids have an edge length of 190 nm\nand complex nanometer gaps (10−20 nm) were preserved."
PAGE2 = "Silica coating gave a shell of about 50 nm (Figure 2d, scale bar: 100 nm)."


def make_pdf(pages: list[str]) -> bytes:
    plt.rcParams["pdf.fonttype"] = 42
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for text in pages:
            fig = plt.figure(figsize=(8.5, 11))
            fig.text(0.05, 0.9, text, fontsize=9, va="top")
            pdf.savefig(fig)
            plt.close(fig)
    return buf.getvalue()


def test_quote_matching_tolerates_layout_but_not_invention():
    pages = ["The gaps (10−20 nm) were pre-\nserved in the mold.", "Edge 190 nm."]
    assert quotes.find_quote("gaps (10-20 nm) were preserved", pages, 1) == 1
    assert quotes.find_quote("Edge 190 nm", pages, 1) == 2  # 말한 쪽이 틀려도 실제 쪽을 찾음
    assert quotes.find_quote("Edge 150 nm", pages, 2) is None  # 숫자가 다르면 확인 안 됨
    assert quotes.find_quote("190 nm", pages, 2) is None  # 너무 짧은 인용은 확인하지 않음


def test_pdf_text_is_readable():
    pdf = make_pdf([PAGE1, PAGE2])
    texts = quotes.page_texts(pdf)
    assert len(texts) == 2 and "190" in texts[0] and "50 nm" in texts[1]


class FakeMessages:
    def __init__(self, payload, stop_reason="end_turn"):
        self.payload, self.stop_reason, self.calls = payload, stop_reason, []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            stop_reason=self.stop_reason, stop_details=SimpleNamespace(category="cyber") if self.stop_reason == "refusal" else None,
            content=[SimpleNamespace(type="text", text=json.dumps(self.payload))], model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=12000, output_tokens=3000), _request_id="req_test")

    async def count_tokens(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(input_tokens=12000)


class FakeClient:
    def __init__(self, payload, stop_reason="end_turn"):
        self.messages = FakeMessages(payload, stop_reason)
        self.beta = SimpleNamespace(messages=self.messages)


PAYLOAD = {
    "values": [
        {"field": "edge", "value": 190, "unit": "nm", "basis": "stated_in_text", "page": 1, "figure": "",
         "quote": "The helicoids have an edge length of 190 nm", "note": ""},
        {"field": "shell_thickness", "value": 50, "unit": "nm", "basis": "measured_from_figure", "page": 2, "figure": "Figure 2d",
         "quote": "Figure 2d, scale bar: 100 nm", "note": "measured against the 100 nm bar"},
        {"field": "gap_depth", "value": 40, "unit": "nm", "basis": "stated_in_text", "page": 1, "figure": "",
         "quote": "The gaps are 40 nm deep", "note": ""},
    ],
    "steps": [{"order": 1, "name": "Silica coating", "conditions": "", "page": 2, "quote": "Silica coating gave a shell of about 50 nm"}],
    "summary": "test",
}


async def _approve(client, project_id: int) -> None:
    current = (await client.get(f"/projects/{project_id}")).json()
    scene = current["scene"]
    scene["publication"] = {"venue": None, "custom": None, "approvals": [
        {"feature": "ai_text_assist", "venue": None, "level": "unknown", "policy": POLICY_VERSION, "approved_at": "2026-11-25T10:00:00Z",
         "checked_rules": True}]}
    res = await client.put(f"/projects/{project_id}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert res.status_code == 200, res.text


async def _cost_approve(client, project_id: int, files: dict) -> int:
    """요금 확인(비용 작업 생성) → 승인. 승인된 비용 작업 번호."""
    est = await client.post(f"/projects/{project_id}/papers/estimate", files=files)
    assert est.status_code == 200, est.text
    job = est.json()["cost_job"]
    assert job["job_status"] == "estimated" and job["items"][0]["price_source"].startswith("Anthropic")
    ok = await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    assert ok.status_code == 200, ok.text
    return job["id"]


@pytest.mark.asyncio
async def test_status_without_key(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    body = (await client.get("/papers/status")).json()
    assert body == {"key_configured": False, "provider": "anthropic", "model": "claude-opus-5-5", "priced": True}


@pytest.mark.asyncio
async def test_estimate_counts_tokens_and_prices(client, app):
    app.state.paper_client = FakeClient(PAYLOAD)
    project = await make_project(client, "Paper estimate")
    files = {"file": ("paper.pdf", make_pdf([PAGE1, PAGE2]), "application/pdf")}
    body = (await client.post(f"/projects/{project['id']}/papers/estimate", files=files)).json()
    assert body["pages"] == 2 and body["input_tokens"] == 12000
    assert body["max_cost_usd"] == pytest.approx(12000 / 1e6 * 4 + 24000 / 1e6 * 20)
    bad = await client.post(f"/projects/{project['id']}/papers/estimate", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "paper_not_pdf"


@pytest.mark.asyncio
async def test_extract_needs_confirmation_then_verifies_quotes_and_logs(client, app, tmp_path):
    fake = FakeClient(PAYLOAD)
    app.state.paper_client = fake
    project = await make_project(client, "Paper extract")
    files = {"file": ("ha2024.pdf", make_pdf([PAGE1, PAGE2]), "application/pdf")}
    blocked = await client.post(f"/projects/{project['id']}/papers/extract", files=files)
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "publication_not_confirmed"
    assert fake.messages.calls == []  # 확인 전에는 아무것도 보내지 않음

    await _approve(client, project["id"])
    no_cost = await client.post(f"/projects/{project['id']}/papers/extract", files=files)
    assert no_cost.status_code == 402 and no_cost.json()["detail"]["code"] == "cost_not_approved"  # 비용 승인 없이는 안 보냄
    assert fake.messages.calls == []
    job_id = await _cost_approve(client, project["id"], files)
    res = await client.post(f"/projects/{project['id']}/papers/extract", files=files, data={"cost_job_id": str(job_id)})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["cost_job"]["job_status"] == "completed"
    assert body["cost_job"]["actual_total_cost"] == pytest.approx(12000 / 1e6 * 4 + 3000 / 1e6 * 20, abs=1e-4)
    assert body["cost_job"]["actual_input_tokens"] == 12000 and body["cost_job"]["actual_output_tokens"] == 3000
    again = await client.post(f"/projects/{project['id']}/papers/extract", files=files, data={"cost_job_id": str(job_id)})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "cost_job_already_used"  # 같은 승인으로 두 번 = 중복 과금 막기
    verified = {v["field"]: (v["verified"], v["verified_page"]) for v in body["values"]}
    assert verified == {"edge": (True, 1), "shell_thickness": (True, 2), "gap_depth": (False, None)}  # 지어낸 인용은 확인 안 됨
    assert body["steps"][0]["verified"] is True
    assert body["usage"]["cost_usd"] == pytest.approx(12000 / 1e6 * 4 + 3000 / 1e6 * 20)
    call = fake.messages.calls[-1]
    assert call["model"] == "claude-opus-5-5" and "fallbacks" not in call  # 다른 단가 모델로 넘어가지 않게
    assert call["messages"][0]["content"][0]["type"] == "document"
    assert call["output_config"]["format"]["type"] == "json_schema"
    log = (app.state.settings.storage_dir / "ai_requests.jsonl").read_text(encoding="utf-8").strip().splitlines()
    record = json.loads(log[-1])
    assert record["file"] == "ha2024.pdf" and len(record["sha256"]) == 64 and record["project_id"] == project["id"]
    assert "data" not in json.dumps(record)  # PDF 내용은 기록하지 않음


@pytest.mark.asyncio
async def test_refusal_is_reported(client, app):
    app.state.paper_client = FakeClient(PAYLOAD, stop_reason="refusal")
    project = await make_project(client, "Paper refusal")
    await _approve(client, project["id"])
    files = {"file": ("p.pdf", make_pdf([PAGE1]), "application/pdf")}
    job_id = await _cost_approve(client, project["id"], files)
    res = await client.post(f"/projects/{project['id']}/papers/extract", files=files, data={"cost_job_id": str(job_id)})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "paper_ai_refused"
    job = (await client.get(f"/costs/jobs/{job_id}")).json()
    assert job["job_status"] == "failed" and job["actual_total_cost"] > 0  # 거절돼도 쓴 토큰은 누적에 남김


@pytest.mark.asyncio
async def test_missing_key_is_a_clear_error(client, app, monkeypatch):
    app.state.paper_client = None
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    project = await make_project(client, "Paper no key")
    files = {"file": ("p.pdf", make_pdf([PAGE1]), "application/pdf")}
    res = await client.post(f"/projects/{project['id']}/papers/estimate", files=files)
    assert res.status_code == 400 and res.json()["detail"]["code"] == "paper_ai_key_missing"


def test_schema_fields_cover_helicoid_inputs():
    names = set(paper_extract.FIELDS) - {"seed_diameter", "other"}
    from app.chiral import schemas as s

    assert names <= set(s.Helicoid.model_fields)


def test_env_file_loads_values_but_skips_blanks_and_existing(tmp_path, monkeypatch):
    from app.config import load_env_file

    env = tmp_path / ".env"
    env.write_text("# 주석\nDATABASE_URL=\nSVS_TEST_A=hello\nSVS_TEST_B='quoted'\nSVS_TEST_C=new\n", encoding="utf-8")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SVS_TEST_A", raising=False)
    monkeypatch.delenv("SVS_TEST_B", raising=False)
    monkeypatch.setenv("SVS_TEST_C", "old")
    load_env_file(env)
    import os

    assert "DATABASE_URL" not in os.environ
    assert os.environ["SVS_TEST_A"] == "hello" and os.environ["SVS_TEST_B"] == "quoted" and os.environ["SVS_TEST_C"] == "old"
    monkeypatch.delenv("SVS_TEST_A")
    monkeypatch.delenv("SVS_TEST_B")


@pytest.mark.asyncio
async def test_reads_go_to_shared_library_and_are_offered_again(client, app):
    """읽은 결과는 논문 보관함에 남고(PDF 는 저장 안 함), 같은 논문을 다른 프로젝트에서 견적하면 '이미 읽음'을 알려 준다."""
    app.state.paper_client = FakeClient(PAYLOAD)
    project = await make_project(client, "Library A")
    await _approve(client, project["id"])
    pdf = make_pdf([PAGE1, PAGE2])
    files = {"file": ("ha2024.pdf", pdf, "application/pdf")}
    job_id = await _cost_approve(client, project["id"], files)
    res = await client.post(f"/projects/{project['id']}/papers/extract", files=files, data={"cost_job_id": str(job_id)})
    assert res.status_code == 200, res.text
    summary = res.json()["read"]
    assert summary["kind"] == "structure" and summary["values_count"] == 3 and summary["verified_count"] == 2
    shelf = (await client.get("/papers/library")).json()
    assert len(shelf) == 1 and shelf[0]["file"] == "ha2024.pdf" and shelf[0]["pages"] == 2
    sha = shelf[0]["sha256"]
    full = (await client.get(f"/papers/library/{sha}/reads/{summary['id']}")).json()
    assert [v["field"] for v in full["result"]["values"]] == ["edge", "shell_thickness", "gap_depth"]
    assert not list((app.state.settings.storage_dir / "papers").rglob("*.pdf"))  # PDF 는 남기지 않음
    other = await make_project(client, "Library B")
    est = (await client.post(f"/projects/{other['id']}/papers/estimate", files=files)).json()
    assert est["previous_read"]["id"] == summary["id"] and est["sha256"] == sha
    missing = await client.get(f"/papers/library/{sha}/reads/20260101000000_abcdef")
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "paper_read_not_found"
    bad = await client.get("/papers/library/notasha/reads/x")
    assert bad.status_code == 404
