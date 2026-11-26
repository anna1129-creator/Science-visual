"""과학 시뮬레이션 스튜디오: 설정 확인(범위 밖 거부) · 2D 확산(FTCS, 질량 보존 · 해석해) · 구형 성장(solve_ivp, 해석해 · 물질 수지) · 결과 · 영상."""

import asyncio

import pytest
from helpers import make_project

from app.simsolvers import models as sims


def test_clean_refuses_instead_of_fixing():
    with pytest.raises(sims.SimError) as e:
        sims.clean("diffusion2d", {"D": -1})
    assert e.value.code == "sim_out_of_range"
    with pytest.raises(sims.SimError) as e:
        sims.clean("diffusion2d", {"speed": 1})
    assert e.value.code == "sim_unknown_param"
    with pytest.raises(sims.SimError) as e:
        sims.clean("nope", {})
    assert e.value.code == "sim_unknown_model"
    p = sims.clean("diffusion2d", {})
    plan = sims.Diffusion2D.plan(p)
    assert plan["r"] <= 0.25 and plan["steps"] >= 1


def test_diffusion_conserves_mass_and_matches_gaussian():
    p = sims.clean("diffusion2d", {"grid": 81, "frames": 5})
    out = sims.Diffusion2D.run(p, lambda a, b: None)
    checks = {c["check"]: c for c in out["checks"]}
    assert checks["stability"]["passed"] and checks["mass_conservation"]["passed"]
    assert checks["analytic_peak"]["passed"], checks["analytic_peak"]["value"]
    assert out["arrays"]["frames"].shape == (5, 81, 81)


def test_too_many_steps_is_refused():
    p = sims.clean("diffusion2d", {"grid": 301, "total_time": 1.0})
    with pytest.raises(sims.SimError) as e:
        sims.Diffusion2D.plan(p)
    assert e.value.code == "sim_too_many_steps"


def test_sphere_growth_matches_analytic_and_mass_balance():
    p = sims.clean("sphere_growth", {})
    out = sims.SphereGrowth.run(p, lambda a, b: None)
    assert all(c["passed"] for c in out["checks"]), out["checks"]
    r_end = out["series"]["radius [m]"][-1]
    assert r_end == pytest.approx((1e-18 + 2 * 1e-9 * 1.02e-5 * 1.0 * 0.05) ** 0.5, rel=1e-4)
    warn = sims.SphereGrowth.plan(sims.clean("sphere_growth", {"c_bulk": 20000, "molar_volume": 1e-4}))
    assert any(w["code"] == "sim_not_quasi_steady" for w in warn["warnings"])


@pytest.mark.asyncio
async def test_api_runs_and_reports_computed_results(client, app):
    project = await make_project(client, "Sim")
    models = (await client.get("/simulation/models")).json()
    assert {m["id"] for m in models} == {"diffusion2d", "sphere_growth"}
    bad = await client.post(f"/projects/{project['id']}/sims/check", json={"model": "diffusion2d", "params": {"grid": 5}})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "sim_out_of_range"
    ok = (await client.post(f"/projects/{project['id']}/sims/check", json={"model": "diffusion2d", "params": {"grid": 41}})).json()
    assert ok["plan"]["r"] <= 0.25
    started = await client.post(f"/projects/{project['id']}/sims", json={"model": "diffusion2d", "params": {"grid": 41, "frames": 4}})
    assert started.status_code == 202 and started.json()["kind"] == "computed"
    run_id = started.json()["id"]
    await asyncio.gather(*list(app.state.sim_tasks))
    meta = (await client.get(f"/projects/{project['id']}/sims/{run_id}")).json()
    assert meta["status"] == "done" and meta["passed"] is True and meta["engine"].startswith("NumPy")
    frame = (await client.get(f"/projects/{project['id']}/sims/{run_id}/frame/3")).json()
    assert frame["count"] == 4 and len(frame["c"]) == 41
    csv = await client.get(f"/projects/{project['id']}/sims/{run_id}/csv")
    assert csv.text.startswith("# computed with NumPy")
    growth = (await client.post(f"/projects/{project['id']}/sims", json={"model": "sphere_growth", "params": {"points": 30}})).json()
    await asyncio.gather(*list(app.state.sim_tasks))
    video = await client.get(f"/projects/{project['id']}/sims/{growth['id']}/video")
    assert video.status_code == 200 and video.content[4:8] == b"ftyp"
    listed = (await client.get(f"/projects/{project['id']}/sims")).json()
    assert len(listed) == 2 and all(r["status"] == "done" for r in listed)
