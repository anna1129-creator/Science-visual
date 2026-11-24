import threading

import numpy as np
import pytest
import pytest_asyncio
from helpers import floats, make_project, ready, upload

from app.datasets import csv_steps


@pytest_asyncio.fixture
async def project(client):
    """빈 프로젝트."""
    return await make_project(client)


async def sample(client, app, project_id: int, name: str) -> dict:
    """견본 추가 뒤 검증 끝난 데이터."""
    res = await client.post(f"/projects/{project_id}/samples", json={"name": name})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    return (await client.get(f"/datasets/{res.json()['dataset']['id']}")).json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name, kind, fmt",
    [("sphere_surface", "mesh", "vtp"), ("wave_points", "points", "csv"), ("distance_grid", "mesh", "vtu"), ("swirl_field", "mesh", "vti")],
)
async def test_samples_are_marked(client, app, project, name, kind, fmt):
    data = await sample(client, app, project["id"], name)
    assert data["status"] == "ready"
    assert data["is_sample"] is True
    assert data["format"] == fmt
    assert data["display"]["kind"] == kind
    events = (await client.get(f"/datasets/{data['id']}/events")).json()
    assert events[0]["kind"] == "sample_generated"
    assert events[0]["detail"]["formula"]


@pytest.mark.asyncio
async def test_unknown_sample(client, project):
    res = await client.post(f"/projects/{project['id']}/samples", json={"name": "fake"})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_sphere_sample_height_is_z(client, app, project):
    data = await sample(client, app, project["id"], "sphere_surface")
    var = next(v for v in data["display"]["variables"] if v["name"] == "height")
    heights = floats((await client.get(f"/datasets/{data['id']}/display/values/{var['index']}")).content)
    points = floats((await client.get(f"/datasets/{data['id']}/display/positions")).content).reshape(-1, 3)
    z = points[:, 2] + data["display"]["origin"][2]
    assert np.allclose(heights, z, atol=1e-6)


@pytest.mark.asyncio
async def test_wave_sample_values(client, app, project):
    data = await sample(client, app, project["id"], "wave_points")
    assert data["meta"]["row_count"] == 41 * 41
    f = next(v for v in data["meta"]["variables"] if v["name"] == "f")
    assert f["min"][0] == pytest.approx(-1.0)
    assert f["max"][0] == pytest.approx(1.0)


@pytest.mark.asyncio
async def test_list_jobs_by_project(client, app):
    a = await make_project(client, "A")
    b = await make_project(client, "B")
    await ready(client, app, a["id"], "a.csv", b"x,y\n1,2\n")
    await ready(client, app, b["id"], "b.csv", b"x,y\n1,2\n")
    jobs = (await client.get("/jobs", params={"project_id": a["id"]})).json()
    assert len(jobs) == 1
    assert jobs[0]["project_id"] == a["id"]
    assert len((await client.get("/jobs")).json()) == 2
    assert len((await client.get("/jobs", params={"limit": 1})).json()) == 1


@pytest.mark.asyncio
async def test_cancel_finished_job(client, app, project):
    started = await upload(client, project["id"], "a.csv", b"x,y\n1,2\n")
    await app.state.runner.drain()
    res = await client.post(f"/jobs/{started['job']['id']}/cancel")
    assert res.status_code == 409
    assert res.json()["detail"] == {"code": "job_finished", "params": {"status": "succeeded"}}


@pytest.mark.asyncio
async def test_cancel_running_validation(client, app, project, monkeypatch):
    gate = threading.Event()
    entered = threading.Event()
    original = csv_steps.step_file

    def slow_file(state):
        entered.set()
        gate.wait(5)
        original(state)

    monkeypatch.setattr(csv_steps, "step_file", slow_file)
    started = await upload(client, project["id"], "a.csv", b"x,y\n1,2\n")
    import asyncio

    while not entered.is_set():
        await asyncio.sleep(0.01)
    busy = await client.delete(f"/datasets/{started['dataset']['id']}")
    assert busy.status_code == 409
    assert busy.json()["detail"]["code"] == "dataset_busy"
    res = await client.post(f"/jobs/{started['job']['id']}/cancel")
    assert res.status_code == 200
    assert res.json()["cancel_requested"] is True
    gate.set()
    await app.state.runner.drain()
    job = (await client.get(f"/jobs/{started['job']['id']}")).json()
    data = (await client.get(f"/datasets/{started['dataset']['id']}")).json()
    assert job["status"] == "cancelled"
    assert data["status"] == "cancelled"
    assert data["display"] is None
    kinds = [e["kind"] for e in (await client.get(f"/datasets/{data['id']}/events")).json()]
    assert kinds[-1] == "validation_cancelled"


@pytest.mark.asyncio
async def test_project_busy_blocks_duplicate_and_delete(client, app, project, monkeypatch):
    gate = threading.Event()
    entered = threading.Event()
    original = csv_steps.step_file

    def slow_file(state):
        entered.set()
        gate.wait(5)
        original(state)

    monkeypatch.setattr(csv_steps, "step_file", slow_file)
    await upload(client, project["id"], "a.csv", b"x,y\n1,2\n")
    import asyncio

    while not entered.is_set():
        await asyncio.sleep(0.01)
    dup = await client.post(f"/projects/{project['id']}/duplicate", json={"name": "c"})
    gone = await client.delete(f"/projects/{project['id']}")
    gate.set()
    await app.state.runner.drain()
    assert dup.status_code == 409
    assert gone.status_code == 409
    assert dup.json()["detail"]["code"] == "project_busy"


@pytest.mark.asyncio
async def test_health_counts_running_jobs(client, app, project, monkeypatch):
    gate = threading.Event()
    entered = threading.Event()
    original = csv_steps.step_file

    def slow_file(state):
        entered.set()
        gate.wait(5)
        original(state)

    monkeypatch.setattr(csv_steps, "step_file", slow_file)
    await upload(client, project["id"], "a.csv", b"x,y\n1,2\n")
    import asyncio

    while not entered.is_set():
        await asyncio.sleep(0.01)
    running = (await client.get("/health")).json()["running_jobs"]
    gate.set()
    await app.state.runner.drain()
    assert running == 1
    assert (await client.get("/health")).json()["running_jobs"] == 0


@pytest.mark.asyncio
async def test_swirl_sample_supports_phase2(client, app, project):
    data = await sample(client, app, project["id"], "swirl_field")
    keys = {v["key"]: v for v in data["meta"]["variables"]}
    assert keys["point:U"]["components"] == 3
    assert keys["point:density"]["max"][0] == pytest.approx(1.0)
    for params in (
        {"kind": "volume", "variable": "point:density"},
        {"kind": "glyphs", "vector": "point:U", "max_count": 500},
        {"kind": "streamlines", "vector": "point:U", "seed": {"kind": "line", "start": [0.3, 0, 0], "end": [0.6, 0, 0], "count": 4}},
    ):
        res = await client.post(f"/datasets/{data['id']}/analyses", json={"params": params})
        assert res.status_code == 202, res.text
    await app.state.runner.drain()
    jobs = (await client.get("/jobs", params={"project_id": project["id"]})).json()
    assert [j["status"] for j in jobs if j["kind"] == "analysis"] == ["succeeded"] * 3
