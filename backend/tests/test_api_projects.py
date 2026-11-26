import pytest
from helpers import dataset_object, make_project, ready, save_scene

CSV = b"x,y,z,p\n0,0,0,1\n1,0,0,2\n0,1,0,3\n"


@pytest.mark.asyncio
async def test_create_project(client):
    body = await make_project(client, "  Wind tunnel  ")
    assert body["name"] == "Wind tunnel"
    assert body["scene_revision"] == 0
    assert body["scene"]["objects"] == []
    assert body["dataset_count"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["", "   ", "x" * 121])
async def test_create_project_bad_name(client, name):
    assert (await client.post("/projects", json={"name": name})).status_code == 422


@pytest.mark.asyncio
async def test_list_most_recent_first(client):
    a = await make_project(client, "A")
    b = await make_project(client, "B")
    await client.patch(f"/projects/{a['id']}", json={"description": "touched"})
    names = [p["name"] for p in (await client.get("/projects")).json()]
    assert names == ["A", "B"]
    assert b["id"] > a["id"]


@pytest.mark.asyncio
async def test_rename_and_describe(client):
    project = await make_project(client)
    res = await client.patch(f"/projects/{project['id']}", json={"name": "Renamed", "description": "Re=1000"})
    assert res.json()["name"] == "Renamed"
    assert res.json()["description"] == "Re=1000"
    res = await client.patch(f"/projects/{project['id']}", json={"description": "only"})
    assert res.json()["name"] == "Renamed"


@pytest.mark.asyncio
async def test_delete_project(client):
    project = await make_project(client)
    assert (await client.delete(f"/projects/{project['id']}")).status_code == 204
    assert (await client.get(f"/projects/{project['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_save_scene_bumps_revision(client):
    project = await make_project(client)
    scene = {"objects": [{"id": "g", "name": "Group", "type": "group"}]}
    res = await client.put(f"/projects/{project['id']}/scene", json={"scene": scene, "base_revision": 0})
    assert res.status_code == 200
    assert res.json()["scene_revision"] == 1
    stored = (await client.get(f"/projects/{project['id']}")).json()
    assert stored["scene"]["objects"][0]["name"] == "Group"
    assert stored["object_count"] == 1


@pytest.mark.asyncio
async def test_save_scene_conflict(client):
    project = await make_project(client)
    url = f"/projects/{project['id']}/scene"
    await client.put(url, json={"scene": {"objects": []}, "base_revision": 0})
    res = await client.put(url, json={"scene": {"objects": []}, "base_revision": 0})
    assert res.status_code == 409
    assert res.json()["detail"] == {"code": "scene_conflict", "params": {"current": 1}}


@pytest.mark.asyncio
async def test_save_scene_invalid(client):
    project = await make_project(client)
    scene = {"objects": [{"id": "a", "name": "A", "type": "geometry"}]}
    res = await client.put(f"/projects/{project['id']}/scene", json={"scene": scene, "base_revision": 0})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_scene_cannot_point_to_other_project_data(client, app):
    mine = await make_project(client, "Mine")
    other = await make_project(client, "Other")
    foreign = await ready(client, app, other["id"], "a.csv", CSV)
    res = await client.put(
        f"/projects/{mine['id']}/scene",
        json={"scene": {"objects": [dataset_object(foreign["id"])]}, "base_revision": 0},
    )
    assert res.status_code == 422
    assert res.json()["detail"] == {"code": "unknown_dataset", "params": {"ids": [foreign["id"]]}}


@pytest.mark.asyncio
async def test_versions_save_list_get(client):
    project = await make_project(client)
    await save_scene(client, project, [{"id": "g", "name": "First", "type": "group"}])
    first = (await client.post(f"/projects/{project['id']}/versions", json={"label": "  baseline  "})).json()
    assert (first["number"], first["label"], first["kind"]) == (1, "baseline", "manual")
    await save_scene(client, project, [])
    second = (await client.post(f"/projects/{project['id']}/versions", json={})).json()
    listed = (await client.get(f"/projects/{project['id']}/versions")).json()
    assert [v["number"] for v in listed] == [2, 1]
    assert [v["object_count"] for v in listed] == [0, 1]
    one = (await client.get(f"/projects/{project['id']}/versions/{first['id']}")).json()
    assert one["scene"]["objects"][0]["name"] == "First"
    assert second["scene_revision"] == 2


@pytest.mark.asyncio
async def test_restore_version(client):
    project = await make_project(client)
    await save_scene(client, project, [{"id": "g", "name": "Keep", "type": "group"}])
    version = (await client.post(f"/projects/{project['id']}/versions", json={"label": "v"})).json()
    await save_scene(client, project, [])
    res = await client.post(f"/projects/{project['id']}/versions/{version['id']}/restore")
    assert res.status_code == 200
    body = res.json()
    assert body["scene"]["objects"][0]["name"] == "Keep"
    assert body["scene_revision"] == 3
    versions = (await client.get(f"/projects/{project['id']}/versions")).json()
    assert [(v["kind"], v["label"], v["object_count"]) for v in versions[:2]] == [
        ("restore", "v1", 1),
        ("backup", "v1", 0),
    ]


@pytest.mark.asyncio
async def test_restore_fails_when_data_was_deleted(client, app):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "a.csv", CSV)
    await save_scene(client, project, [dataset_object(data["id"])])
    version = (await client.post(f"/projects/{project['id']}/versions", json={})).json()
    await save_scene(client, project, [])
    assert (await client.delete(f"/datasets/{data['id']}")).status_code == 204
    res = await client.post(f"/projects/{project['id']}/versions/{version['id']}/restore")
    assert res.status_code == 409
    assert res.json()["detail"] == {"code": "version_missing_datasets", "params": {"ids": [data["id"]]}}


@pytest.mark.asyncio
async def test_version_of_other_project_404(client):
    a = await make_project(client, "A")
    b = await make_project(client, "B")
    version = (await client.post(f"/projects/{a['id']}/versions", json={})).json()
    assert (await client.get(f"/projects/{b['id']}/versions/{version['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_duplicate_copies_data_and_remaps_scene(client, app):
    project = await make_project(client, "Source")
    data = await ready(client, app, project["id"], "a.csv", CSV)
    await save_scene(client, project, [dataset_object(data["id"])])
    res = await client.post(f"/projects/{project['id']}/duplicate", json={"name": "Copy"})
    assert res.status_code == 201
    copy = res.json()
    assert copy["name"] == "Copy"
    assert copy["dataset_count"] == 1
    twin = (await client.get(f"/projects/{copy['id']}/datasets")).json()[0]
    assert twin["id"] != data["id"]
    assert twin["sha256"] == data["sha256"]
    assert twin["status"] == "ready"
    assert copy["scene"]["objects"][0]["data"]["dataset_id"] == twin["id"]
    positions = await client.get(f"/datasets/{twin['id']}/display/positions")
    assert positions.status_code == 200
    kinds = [e["kind"] for e in (await client.get(f"/datasets/{twin['id']}/events")).json()]
    assert kinds[0] == "uploaded"
    assert kinds[-1] == "duplicated_from"
    versions = (await client.get(f"/projects/{copy['id']}/versions")).json()
    assert [v["kind"] for v in versions] == ["duplicate"]


@pytest.mark.asyncio
async def test_shared_original_kept_until_last_user_deleted(client, app):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "a.csv", CSV)
    copy = (await client.post(f"/projects/{project['id']}/duplicate", json={"name": "Copy"})).json()
    storage = app.state.storage
    await client.delete(f"/projects/{project['id']}")
    assert storage.has_original(data["sha256"])
    await client.delete(f"/projects/{copy['id']}")
    assert not storage.has_original(data["sha256"])


@pytest.mark.asyncio
async def test_delete_project_removes_versions_and_jobs(client, app):
    project = await make_project(client)
    await ready(client, app, project["id"], "a.csv", CSV)
    await client.post(f"/projects/{project['id']}/versions", json={})
    await client.delete(f"/projects/{project['id']}")
    jobs = (await client.get("/jobs", params={"project_id": project["id"]})).json()
    assert jobs == []


@pytest.mark.asyncio
async def test_mode_is_chosen_at_creation_or_inferred(client):
    """프로젝트 하나 = 모드 하나: 만들 때 고르고, 예전 프로젝트는 내용으로 짐작."""
    made = (await client.post("/projects", json={"name": "Sim", "mode": "simulation"})).json()
    assert made["mode"] == "simulation" and made["scene"]["mode"] == "simulation"
    blank = (await client.post("/projects", json={"name": "Old"})).json()
    assert blank["mode"] is None  # 모르면 화면이 고르게 함
    bad = await client.post("/projects", json={"name": "Bad", "mode": "music"})
    assert bad.status_code == 422
    from app.projects.scene import infer_mode

    assert infer_mode({"objects": [{"type": "geometry", "shape": {"kind": "chiral"}}]}) == "animation"
    assert infer_mode({"objects": [{"type": "dataset"}]}) == "dataviz"
    assert infer_mode({"objects": [{"type": "dataset"}]}, has_simulation=True) == "simulation"
    listed = {p["name"]: p["mode"] for p in (await client.get("/projects")).json()}
    assert listed["Sim"] == "simulation" and listed["Old"] is None
