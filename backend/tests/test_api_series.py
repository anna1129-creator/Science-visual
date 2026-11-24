import io
import json
import zipfile

import numpy as np
import pytest
import pytest_asyncio
import pyvista as pv
from helpers import make_project, ready, save_scene


def step_mesh(t: float | None, scale: float) -> pv.PolyData:
    """시각 t 의 구. p = scale * z."""
    mesh = pv.Sphere(theta_resolution=8, phi_resolution=6)
    mesh.clear_data()
    mesh.point_data["p"] = np.asarray(mesh.points)[:, 2] * scale
    if t is not None:
        mesh.field_data["TimeValue"] = [t]
    return mesh


@pytest_asyncio.fixture
async def steps(client, app, tmp_path):
    """시각 0.2 · 0.0 · 0.1 순서로 올린 파일 셋."""
    project = await make_project(client)
    out = []
    for i, (t, scale) in enumerate([(0.2, 3.0), (0.0, 1.0), (0.1, 2.0)]):
        path = tmp_path / f"step{i}.vtp"
        step_mesh(t, scale).save(str(path))
        out.append(await ready(client, app, project["id"], f"step{i}.vtp", path.read_bytes()))
    return {"project": project, "datasets": out}


async def make_series(client, project_id: int, ids: list[int], name: str = "Run 1"):
    """시계열 만들기 요청."""
    return await client.post(f"/projects/{project_id}/series", json={"name": name, "dataset_ids": ids})


@pytest.mark.asyncio
async def test_series_sorted_by_time_value(client, steps):
    ids = [d["id"] for d in steps["datasets"]]
    res = await make_series(client, steps["project"]["id"], ids)
    assert res.status_code == 201
    body = res.json()
    assert body["time_source"] == "field"
    assert body["times"] == [0.0, 0.1, 0.2]
    assert body["dataset_ids"] == [ids[1], ids[2], ids[0]]


@pytest.mark.asyncio
async def test_series_stats_span_all_steps(client, steps):
    body = (await make_series(client, steps["project"]["id"], [d["id"] for d in steps["datasets"]])).json()
    stats = body["stats"]["point:p"]
    single = steps["datasets"][0]["meta"]["variables"][0]
    assert stats["max"][0] == pytest.approx(single["max"][0])
    assert stats["min"][0] == pytest.approx(single["min"][0])
    assert stats["max"][0] == pytest.approx(3 * steps["datasets"][1]["meta"]["variables"][0]["max"][0])


@pytest.mark.asyncio
async def test_series_without_time_keeps_order(client, app, tmp_path):
    project = await make_project(client)
    ids = []
    for i in range(2):
        path = tmp_path / f"n{i}.vtp"
        step_mesh(None, 1.0).save(str(path))
        ids.append((await ready(client, app, project["id"], f"n{i}.vtp", path.read_bytes()))["id"])
    body = (await make_series(client, project["id"], list(reversed(ids)))).json()
    assert body["time_source"] == "order"
    assert body["times"] == [None, None]
    assert body["dataset_ids"] == list(reversed(ids))


@pytest.mark.asyncio
async def test_series_rejects_duplicate_times(client, app, tmp_path):
    project = await make_project(client)
    ids = []
    for i in range(2):
        path = tmp_path / f"d{i}.vtp"
        step_mesh(0.5, 1.0).save(str(path))
        ids.append((await ready(client, app, project["id"], f"d{i}.vtp", path.read_bytes()))["id"])
    res = await make_series(client, project["id"], ids)
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "series_duplicate_times"


@pytest.mark.asyncio
async def test_series_rejects_csv(client, app, steps):
    csv = await ready(client, app, steps["project"]["id"], "a.csv", b"x,y,z\n0,0,0\n")
    res = await make_series(client, steps["project"]["id"], [steps["datasets"][0]["id"], csv["id"]])
    assert res.json()["detail"]["code"] == "series_vtk_only"


@pytest.mark.asyncio
async def test_series_rejects_other_project(client, app, steps, tmp_path):
    other = await make_project(client, "Other")
    path = tmp_path / "o.vtp"
    step_mesh(1.0, 1.0).save(str(path))
    foreign = await ready(client, app, other["id"], "o.vtp", path.read_bytes())
    res = await make_series(client, steps["project"]["id"], [steps["datasets"][0]["id"], foreign["id"]])
    assert res.json()["detail"] == {"code": "unknown_dataset", "params": {"ids": [foreign["id"]]}}


@pytest.mark.asyncio
@pytest.mark.parametrize("ids_count, status", [(1, 422)])
async def test_series_needs_two(client, steps, ids_count, status):
    res = await make_series(client, steps["project"]["id"], [steps["datasets"][0]["id"]])
    assert res.status_code == status


@pytest.mark.asyncio
async def test_series_duplicate_members(client, steps):
    first = steps["datasets"][0]["id"]
    res = await make_series(client, steps["project"]["id"], [first, first])
    assert res.json()["detail"]["code"] == "series_duplicate_members"


def series_object(series: dict, index: int) -> dict:
    """시계열을 가리키는 장면 물체."""
    return {
        "id": "s1", "name": "Series", "type": "dataset",
        "data": {"dataset_id": series["dataset_ids"][index], "series_id": series["id"], "time_index": index},
    }


@pytest.mark.asyncio
async def test_scene_series_binding_checked(client, steps):
    series = (await make_series(client, steps["project"]["id"], [d["id"] for d in steps["datasets"]])).json()
    await save_scene(client, steps["project"], [series_object(series, 2)])
    bad = series_object(series, 1)
    bad["data"]["dataset_id"] = series["dataset_ids"][0]
    current = (await client.get(f"/projects/{steps['project']['id']}")).json()["scene_revision"]
    res = await client.put(
        f"/projects/{steps['project']['id']}/scene", json={"scene": {"objects": [bad]}, "base_revision": current}
    )
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "series_step_mismatch"


@pytest.mark.asyncio
async def test_scene_unknown_series(client, steps):
    obj = {"id": "s1", "name": "S", "type": "dataset", "data": {"dataset_id": steps["datasets"][0]["id"], "series_id": 99}}
    res = await client.put(f"/projects/{steps['project']['id']}/scene", json={"scene": {"objects": [obj]}, "base_revision": 0})
    assert res.json()["detail"] == {"code": "unknown_series", "params": {"id": 99}}


@pytest.mark.asyncio
async def test_member_and_series_protected(client, steps):
    series = (await make_series(client, steps["project"]["id"], [d["id"] for d in steps["datasets"]])).json()
    res = await client.delete(f"/datasets/{series['dataset_ids'][0]}")
    assert res.status_code == 409
    assert res.json()["detail"] == {"code": "dataset_in_series", "params": {"series": ["Run 1"]}}
    await save_scene(client, steps["project"], [series_object(series, 0)])
    res = await client.delete(f"/series/{series['id']}")
    assert res.json()["detail"]["code"] == "series_in_use"
    await save_scene(client, steps["project"], [])
    assert (await client.delete(f"/series/{series['id']}")).status_code == 204
    assert (await client.delete(f"/datasets/{series['dataset_ids'][0]}")).status_code == 204


@pytest.mark.asyncio
async def test_list_series(client, steps):
    await make_series(client, steps["project"]["id"], [d["id"] for d in steps["datasets"]])
    listed = (await client.get(f"/projects/{steps['project']['id']}/series")).json()
    assert [s["name"] for s in listed] == ["Run 1"]


@pytest.mark.asyncio
async def test_duplicate_project_copies_series(client, steps):
    series = (await make_series(client, steps["project"]["id"], [d["id"] for d in steps["datasets"]])).json()
    await save_scene(client, steps["project"], [series_object(series, 1)])
    copy = (await client.post(f"/projects/{steps['project']['id']}/duplicate", json={"name": "Copy"})).json()
    copied = (await client.get(f"/projects/{copy['id']}/series")).json()
    assert len(copied) == 1
    assert copied[0]["id"] != series["id"]
    assert copied[0]["times"] == series["times"]
    binding = copy["scene"]["objects"][0]["data"]
    assert binding["series_id"] == copied[0]["id"]
    assert binding["dataset_id"] == copied[0]["dataset_ids"][1]


@pytest.mark.asyncio
async def test_export_import_keeps_series(client, app, steps):
    series = (await make_series(client, steps["project"]["id"], [d["id"] for d in steps["datasets"]])).json()
    await save_scene(client, steps["project"], [series_object(series, 2)])
    exported = (await client.get(f"/projects/{steps['project']['id']}/export")).content
    payload = json.loads(zipfile.ZipFile(io.BytesIO(exported)).read("project.json"))
    assert payload["series"][0]["dataset_keys"] == series["dataset_ids"]
    imported = (await client.post("/projects/import", files={"file": ("p.svs.zip", exported)})).json()
    await app.state.runner.drain()
    new_series = (await client.get(f"/projects/{imported['id']}/series")).json()
    binding = imported["scene"]["objects"][0]["data"]
    assert binding["series_id"] == new_series[0]["id"]
    assert binding["dataset_id"] == new_series[0]["dataset_ids"][2]
    assert new_series[0]["stats"]["point:p"]["components"] == 1


@pytest.mark.asyncio
async def test_delete_project_removes_series(client, steps):
    await make_series(client, steps["project"]["id"], [d["id"] for d in steps["datasets"]])
    assert (await client.delete(f"/projects/{steps['project']['id']}")).status_code == 204
    assert (await client.get(f"/projects/{steps['project']['id']}/series")).status_code == 404
