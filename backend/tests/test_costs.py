"""비용 통제(모의 비용): 지시서 9장의 시험 12가지 + 사양 · 단가 변경 재승인, 확정 금액은 중복 합산하지 않음."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.costs import service as cs
from app.costs.models import CostEntry

RATE = {"name": "Test GPU", "usd_per_hour": 2.0, "source": "test"}


def other(amount: float) -> dict:
    return {"service": "other", "amount_usd": amount, "name": "mock", "source": "test"}


async def make_job(client, key: str, items: list[dict], kind: str = "mock", project_id=None) -> dict:
    res = await client.post("/costs/jobs", json={"kind": kind, "title": key, "items": items, "idempotency_key": f"test-{key}", "project_id": project_id})
    assert res.status_code == 201, res.text
    return res.json()


async def approve(client, job: dict, ack: bool = False):
    return await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"], "over_budget_ack": ack})


async def spend(client, job: dict, amount: float, service: str = "other", **extra) -> None:
    res = await client.post(f"/costs/jobs/{job['id']}/actual", json={"service": service, "amount_usd": amount, **extra})
    assert res.status_code == 201, res.text


@pytest.mark.asyncio
async def test_01_under_limit_normal_approval(client):
    job = await make_job(client, "small", [other(4.0)])
    assert job["checks"]["reasons"] == [] and job["checks"]["spent_total"] == 0
    res = await approve(client, job)
    assert res.status_code == 200 and res.json()["approval_type"] == "normal" and res.json()["job_status"] == "approved"


@pytest.mark.asyncio
async def test_02_03_over_job_limit_needs_exception_and_only_for_that_job(client):
    big = await make_job(client, "big", [other(12.0)])
    assert [r["code"] for r in big["checks"]["reasons"]] == ["job_limit"] and big["checks"]["over_budget_amount"] == 2.0
    blocked = await approve(client, big)
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "cost_over_budget_needs_ack"
    ok = await approve(client, big, ack=True)
    assert ok.status_code == 200 and ok.json()["approval_type"] == "over_budget"
    second = await make_job(client, "big2", [other(11.0)])
    again = await approve(client, second)  # 앞의 초과 승인이 다음 작업까지 가지 않음
    assert again.status_code == 409 and again.json()["detail"]["code"] == "cost_over_budget_needs_ack"
    settings = (await client.get("/costs/settings")).json()["settings"]
    assert settings["job_limit_usd"] == 10.0  # 기본 한도는 그대로
    log = (await client.get("/costs/approvals")).json()
    assert log[0]["approval_type"] == "over_budget" and log[0]["job_id"] == big["id"] and log[0]["decided_at"]


@pytest.mark.asyncio
async def test_04_rejected_job_never_runs(client, app):
    job = await make_job(client, "no", [other(3.0)], kind="paid_x")
    res = await client.post(f"/costs/jobs/{job['id']}/reject")
    assert res.json()["job_status"] == "rejected"
    async with app.state.db.sessions() as session:
        with pytest.raises(cs.CostError) as exc:
            await cs.require_approved(session, job["id"], project_id=None, kind="paid_x")
        assert exc.value.code == "cost_not_approved"
        with pytest.raises(cs.CostError):
            await cs.require_approved(session, None, project_id=None, kind="paid_x")


@pytest.mark.asyncio
async def test_05_monthly_limit_exception(client):
    earlier = await make_job(client, "earlier", [other(9.0)])
    assert (await approve(client, earlier)).status_code == 200
    await spend(client, earlier, 9.0)
    await client.post(f"/costs/jobs/{earlier['id']}/finish", json={"status": "completed"})
    for i in range(2):
        j = await make_job(client, f"e{i}", [other(9.0)])
        await approve(client, j)
        await spend(client, j, 9.0)
        await client.post(f"/costs/jobs/{j['id']}/finish", json={"status": "completed"})
    job = await make_job(client, "month", [other(5.0)])  # 27 + 5 = 32 > 30
    reasons = {r["code"]: r for r in job["checks"]["reasons"]}
    assert set(reasons) == {"monthly_limit"} and reasons["monthly_limit"]["over"] == 2.0
    assert job["checks"]["spent_month"] == 27.0 and job["checks"]["month_after"] == 32.0
    assert (await approve(client, job)).status_code == 409
    assert (await approve(client, job, ack=True)).json()["approval_type"] == "over_budget"


@pytest.mark.asyncio
async def test_06_07_llm_cost_before_call_and_actual_tokens(client):
    item = {"service": "llm_api", "provider": "anthropic", "model": "claude-opus-5-5", "input_tokens": 100_000, "output_tokens": 10_000}
    job = await make_job(client, "llm", [item])
    priced = job["items"][0]
    assert priced["unit_input"] == 4.0 and priced["unit_output"] == 20.0 and priced["margin"] == 0.2  # 출력 상한이 아니면 여유 20 %
    assert job["estimated_total_cost"] == pytest.approx((0.4 + 0.2) * 1.2)
    unknown = await client.post("/costs/jobs", json={"kind": "x", "title": "openai", "idempotency_key": "openai-1",
                                                     "items": [{**item, "provider": "openai", "model": "gpt-unknown"}]})
    assert unknown.status_code == 409 and unknown.json()["detail"]["code"] == "cost_price_unknown"  # 가격 모르면 막음
    await approve(client, job)
    await spend(client, job, 0.5, service="llm_api", provider="anthropic", model="claude-opus-5-5", input_tokens=98_000, output_tokens=7_000)
    out = (await client.get(f"/costs/jobs/{job['id']}")).json()
    assert out["actual_input_tokens"] == 98_000 and out["actual_output_tokens"] == 7_000 and out["actual"]["llm_api"] == 0.5


@pytest.mark.asyncio
async def test_08_09_gpu_approval_actual_and_difference(client):
    blocked = await client.post("/costs/jobs", json={"kind": "gpu_render", "title": "g", "idempotency_key": "gpu-0",
                                                     "items": [{"service": "cloud_gpu_instance", "gpu_type": "Test GPU", "hours": 1}]})
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "cost_price_unknown"  # 단가를 넣기 전에는 막음
    await client.put("/costs/settings", json={"gpu_rates": [RATE]})
    job = await make_job(client, "gpu-1", [{"service": "cloud_gpu_instance", "gpu_type": "Test GPU", "hours": 1.0, "startup_minutes": 6}], kind="gpu_render")
    assert job["estimated_total_cost"] == pytest.approx(2.0 * 1.1 * 1.2)  # (1 시간 + 시작 6 분) × 단가 × 여유
    assert job["gpu_type"] == "Test GPU"
    await approve(client, job)
    await spend(client, job, 2.0 * 0.75, service="cloud_gpu_instance", gpu_seconds=2700, note="worker report 45 min")
    done = (await client.post(f"/costs/jobs/{job['id']}/finish", json={"status": "completed"})).json()
    assert done["gpu_runtime_seconds"] == 2700 and done["actual_total_cost"] == 1.5
    assert done["difference"] == pytest.approx(1.5 - 2.64)


@pytest.mark.asyncio
async def test_10_total_and_month_are_separate(client, app):
    job = await make_job(client, "tm", [other(5.0)])
    await approve(client, job)
    await spend(client, job, 3.0)
    async with app.state.db.sessions() as session:
        session.add(CostEntry(job_id=None, service="llm_api", amount_usd=7.0, created_at=datetime.now(timezone.utc) - timedelta(days=45)))
        await session.commit()
    summary = (await client.get("/costs/summary")).json()
    assert summary["total"] == 10.0 and summary["month"] == 3.0
    assert summary["llm_total"] == 7.0 and summary["by_service"]["other"] == 3.0
    assert summary["reserved"] == 2.0 and summary["month_remaining"] == 30 - 3 - 2  # 승인했지만 아직 안 쓴 2 달러는 예약
    snap = (await client.get("/costs/snapshot")).json()
    assert snap["total"] == 10.0 and snap["month"] == 3.0


@pytest.mark.asyncio
async def test_11_concurrent_approvals_cannot_jointly_exceed(client):
    a = await make_job(client, "ca", [other(9.0)])
    b = await make_job(client, "cb", [other(9.0)])
    c = await make_job(client, "cc", [other(9.0)])
    d = await make_job(client, "cd", [other(9.0)])
    results = await asyncio.gather(*(approve(client, j) for j in (a, b, c, d)))
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 200, 200, 409]  # 9 × 3 = 27 예약 → 네 번째는 30 을 넘어 따로 승인 필요
    held = (await client.get("/costs/summary")).json()["reserved"]
    assert held == 27.0


@pytest.mark.asyncio
async def test_12_cancel_and_retry_costs_are_kept(client):
    job = await make_job(client, "retry", [other(6.0)])
    await approve(client, job)
    await spend(client, job, 1.0, attempt=1, note="first try failed")
    await spend(client, job, 1.2, attempt=2, note="retry")
    out = (await client.post(f"/costs/jobs/{job['id']}/finish", json={"status": "cancelled"})).json()
    assert out["job_status"] == "cancelled" and out["actual_total_cost"] == 2.2
    summary = (await client.get("/costs/summary")).json()
    assert summary["total"] == 2.2 and summary["reserved"] == 0.0  # 취소해도 쓴 돈은 남고 예약은 풀림
    entries = (await client.get(f"/costs/jobs/{job['id']}/entries")).json()
    assert [e["attempt"] for e in entries] == [1, 2]


@pytest.mark.asyncio
async def test_spec_or_price_change_needs_new_approval(client):
    await client.put("/costs/settings", json={"gpu_rates": [RATE]})
    job = await make_job(client, "price", [{"service": "blender_gpu", "gpu_type": "Test GPU", "hours": 1}])
    wrong = await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": "0" * 64})
    assert wrong.json()["detail"]["code"] == "cost_spec_changed"
    await client.put("/costs/settings", json={"gpu_rates": [{**RATE, "usd_per_hour": 3.0}]})  # 단가가 바뀜
    changed = await approve(client, job)
    assert changed.status_code == 409 and changed.json()["detail"]["code"] == "cost_spec_changed"
    fresh = await make_job(client, "price", [{"service": "blender_gpu", "gpu_type": "Test GPU", "hours": 1}])  # 같은 키 → 새 작업
    assert fresh["id"] != job["id"] and fresh["items"][0]["usd_per_hour"] == 3.0


@pytest.mark.asyncio
async def test_confirming_an_estimate_does_not_double_count(client):
    job = await make_job(client, "confirm", [other(5.0)])
    await approve(client, job)
    await spend(client, job, 2.0)
    entry = (await client.get(f"/costs/jobs/{job['id']}/entries")).json()[0]
    assert entry["confirmed"] is False
    await client.put(f"/costs/entries/{entry['id']}", json={"amount_usd": 2.3, "note": "provider invoice"})
    summary = (await client.get("/costs/summary")).json()
    assert summary["total"] == 2.3 and summary["unconfirmed"] == 0.0


@pytest.mark.asyncio
async def test_same_key_same_spec_returns_same_job_and_settings_validate(client):
    a = await make_job(client, "same", [other(1.0)])
    b = await make_job(client, "same", [other(1.0)])
    assert a["id"] == b["id"]
    bad = await client.put("/costs/settings", json={"not_a_setting": 1})
    assert bad.status_code == 422
    fixed = (await client.get("/costs/settings")).json()["fixed"]
    assert fixed == {"approval_required": True, "auto_run_over_limit": False}


@pytest.mark.asyncio
async def test_final_gpu_package_needs_approval_and_records_runtime_once(client, app, tmp_path):
    import dataclasses
    import io
    import json
    import zipfile

    from PIL import Image

    from app.storyboard.examples import EXAMPLES
    from app.storyboard.schema import Storyboard

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    board = Storyboard.model_validate(EXAMPLES["kuzyk2012_helix"]).model_dump()
    pid = (await client.post("/storyboard/project", json={"storyboard": board})).json()["project_id"]
    base = {"target": "cloud_package", "output": "png", "profile": "final", "resolution": "custom", "width": 32, "height": 18, "fps": 2}
    blocked = await client.post(f"/projects/{pid}/renders", json={"settings": base})
    assert blocked.status_code == 402 and blocked.json()["detail"]["code"] == "cost_not_approved"  # 승인 없이 GPU 꾸러미 없음
    await client.put("/costs/settings", json={"gpu_rates": [RATE]})
    job = await make_job(client, "gpu-final", [{"service": "cloud_gpu_instance", "gpu_type": "Test GPU", "hours": 0.5}], kind="gpu_render", project_id=pid)
    await approve(client, job)
    res = await client.post(f"/projects/{pid}/renders", json={"settings": {**base, "cost_job_id": job["id"]}})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    archive = tmp_path / "p.zip"
    archive.write_bytes((await client.get(f"/renders/{render['id']}/files/cloud_package.zip")).content)
    pkg = json.loads(zipfile.ZipFile(archive).read("svs_cloud/package/package.json"))
    assert pkg["cost"]["job_id"] == job["id"] and pkg["cost"]["usd_per_hour"] == 2.0
    again = await client.post(f"/projects/{pid}/renders", json={"settings": {**base, "cost_job_id": job["id"]}})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "cost_job_already_used"  # 같은 승인으로 두 번 = 중복 과금 막기

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(render["report"]["frames"]):
            img = io.BytesIO()
            Image.new("RGB", (32, 18)).save(img, "PNG")
            zf.writestr(f"frames/frame_{i:05d}.png", img.getvalue())
        zf.writestr("frames/worker_report.json", json.dumps({"started_at": "2026-11-26T01:00:00+00:00", "gpu_seconds": 1800.0}))
    for _ in range(2):
        out = await client.post(f"/projects/{pid}/final/import", data={"render_id": str(render["id"])},
                                files={"file": ("svs_frames.zip", buf.getvalue(), "application/zip")})
        assert out.status_code == 200, out.text
    summary = (await client.get("/costs/summary")).json()
    assert summary["gpu_hours"] == 0.5 and summary["gpu_total"] == 1.0 and summary["unconfirmed"] == 1.0  # 두 번 넣어도 한 번만
    stopped = (await client.post(f"/costs/jobs/{job['id']}/gpu-stopped", json={"note": "pod stopped"})).json()
    assert stopped["gpu_stopped_at"] and stopped["gpu_stop_note"] == "pod stopped"
