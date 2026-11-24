import numpy as np
import pytest
import pytest_asyncio
import pyvista as pv
from helpers import make_project, ready, vtk_bytes
from pydantic import ValidationError

from app.datasets.values import outlier_report
from app.projects.graph import Graph

CSV = b"x,y,z,p\n" + b"".join(f"{i},0,0,{v}\n".encode() for i, v in enumerate([1, 2, 2, 3, 2, 1, 2, 3, 2, 100]))


@pytest_asyncio.fixture
async def project(client):
    """빈 프로젝트."""
    return await make_project(client)


# ---------- 이상값 ----------

def test_outlier_report_tukey():
    """값이 10개면 z 는 최대 (n-1)/√n ≈ 2.85 라 |z|>3 으로는 100 을 못 잡는다. 그래서 Tukey 기준을 함께 보인다."""
    report = outlier_report(np.array([1, 2, 2, 3, 2, 1, 2, 3, 2, 100], dtype=float).reshape(-1, 1), None)
    assert (report["q1"], report["median"], report["q3"]) == (2.0, 2.0, 2.75)
    assert report["upper"] == pytest.approx(2.75 + 1.5 * 0.75)
    assert (report["below"], report["above"]) == (0, 1)
    assert report["z_count"] == 0
    assert "Tukey" in report["method"]


def test_outlier_report_z_on_larger_sample():
    values = np.concatenate([np.ones(99), [100.0]]).reshape(-1, 1)
    assert outlier_report(values, None)["z_count"] == 1


def test_outlier_report_vector_and_nan():
    values = np.array([[3, 4, 0], [0, 0, 1], [np.nan, 0, 0]], dtype=float)
    report = outlier_report(values, "magnitude")
    assert report["values"] == "magnitude"
    assert (report["count"], report["finite"], report["nan"]) == (3, 2, 1)
    assert outlier_report(values, 1)["values"] == "component 1"


def test_outlier_report_all_nan():
    report = outlier_report(np.array([[np.nan]]), None)
    assert report["finite"] == 0
    assert report["above"] == 0


@pytest.mark.asyncio
async def test_outliers_endpoint_uses_all_rows(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", CSV)
    res = await client.get(f"/datasets/{data['id']}/outliers", params={"variable": "point:p"})
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 10
    assert body["above"] == 1
    assert body["max"] == 100


@pytest.mark.asyncio
async def test_outliers_full_data_not_display_sample(client, app, project):
    rows = "".join(f"{i},0,0,{1000 if i == 1501 else 1}\n" for i in range(3000))
    data = await ready(client, app, project["id"], "big.csv", ("x,y,z,p\n" + rows).encode())
    assert data["display"]["stride"] == 3
    body = (await client.get(f"/datasets/{data['id']}/outliers", params={"variable": "point:p"})).json()
    assert body["count"] == 3000
    assert body["max"] == 1000


@pytest.mark.asyncio
async def test_outliers_vtk(client, app, project, tmp_path):
    mesh = pv.Sphere()
    mesh.point_data["v"] = np.asarray(mesh.points)
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    body = (await client.get(f"/datasets/{data['id']}/outliers", params={"variable": "point:v", "component": "2"})).json()
    assert body["values"] == "component 2"
    assert body["count"] == mesh.n_points


@pytest.mark.asyncio
async def test_outliers_unknown_variable(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", CSV)
    res = await client.get(f"/datasets/{data['id']}/outliers", params={"variable": "point:nope"})
    assert res.json()["detail"]["code"] == "unknown_variable"


# ---------- 어시스턴트 API ----------

@pytest.mark.asyncio
async def test_assistant_endpoint(client, app, project):
    await ready(client, app, project["id"], "a.csv", CSV)
    res = await client.post(
        f"/projects/{project['id']}/assistant", json={"text": "압력을 파란색에서 빨간색으로 보여 줘", "scene": {"objects": []}}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["planner"] == "rules"
    assert body["actions"][0]["type"] == "add_dataset"
    assert body["actions"][0]["variable"] == "point:p"
    assert body["actions"][0]["color_map"] == "coolwarm"


@pytest.mark.asyncio
async def test_assistant_ignores_unfinished_data(client, app, project):
    await client.post(f"/projects/{project['id']}/datasets", files={"file": ("bad.csv", b"x,x\n1,2\n")})
    await app.state.runner.drain()
    body = (await client.post(f"/projects/{project['id']}/assistant", json={"text": "show p", "scene": {}})).json()
    assert [n["code"] for n in body["notes"]] == ["assistant.no_dataset"]


@pytest.mark.asyncio
async def test_assistant_rejects_bad_input(client, project):
    assert (await client.post(f"/projects/{project['id']}/assistant", json={"text": "", "scene": {}})).status_code == 422
    assert (await client.post("/projects/999/assistant", json={"text": "help", "scene": {}})).status_code == 404


@pytest.mark.asyncio
async def test_capabilities_say_rules_only(client):
    body = (await client.get("/capabilities")).json()
    assert body["assistant"] == {"planner": "rules", "external_requests": False}
    assert body["features"]["ai_assistant"]["implemented"] is False
    assert body["features"]["command_assistant"]["implemented"] is True
    assert body["processing"] == ["threshold", "calculator", "resample", "cell_to_point"]


# ---------- 프리셋 ----------

@pytest.mark.asyncio
async def test_presets_roundtrip(client):
    display = {"kind": "display", "name": "My blue", "data": {"color_map": "coolwarm", "point_size": 4}}
    style = {"kind": "style", "name": "Paper white", "data": {"view": {"grid": False, "axes": True, "up_axis": "z", "background": "#ffffff"}}}
    graph = {"kind": "graph", "name": "Iso chain", "data": {"nodes": [{"id": "n1", "type": "contour", "name": "Iso", "position": [0, 0]}]}}
    for body in (display, style, graph):
        assert (await client.post("/presets", json=body)).status_code == 201
    listed = (await client.get("/presets")).json()
    assert [p["name"] for p in listed] == ["Iso chain", "My blue", "Paper white"]
    assert listed[1]["data"]["material"]["base_color"] == "#9aa4b2"
    only = (await client.get("/presets", params={"kind": "style"})).json()
    assert [p["name"] for p in only] == ["Paper white"]
    assert (await client.delete(f"/presets/{listed[0]['id']}")).status_code == 204
    assert (await client.delete(f"/presets/{listed[0]['id']}")).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"kind": "display", "name": "x", "data": {"color_map": "rainbow"}},
        {"kind": "display", "name": "", "data": {}},
        {"kind": "style", "name": "x", "data": {"view": {"background": "white"}}},
        {"kind": "graph", "name": "x", "data": {"nodes": [{"id": "a", "type": "unknown", "name": "a", "position": [0, 0]}]}},
        {"kind": "other", "name": "x", "data": {}},
        {"kind": "display", "name": "x", "data": {"color_map": "viridis", "extra": 1}},
    ],
)
async def test_presets_validated(client, body):
    assert (await client.post("/presets", json=body)).status_code == 422


# ---------- 노드 그래프 ----------

def node(id_: str, type_: str = "threshold", **extra) -> dict:
    """노드 하나."""
    return {"id": id_, "type": type_, "name": id_, "position": [0, 0], **extra}


def edge(id_: str, source: str, target: str, target_handle: str = "in") -> dict:
    """연결 하나."""
    return {"id": id_, "source": source, "source_handle": "out", "target": target, "target_handle": target_handle}


def test_graph_valid_chain():
    graph = Graph.model_validate(
        {"nodes": [node("d", "dataset"), node("t"), node("s", "surface"), node("o", "scene_output")],
         "edges": [edge("e1", "d", "t"), edge("e2", "t", "s"), edge("e3", "s", "o")]}
    )
    assert len(graph.edges) == 3


@pytest.mark.parametrize(
    "graph, message",
    [
        ({"nodes": [node("a"), node("a")]}, "duplicate node"),
        ({"nodes": [node("a")], "edges": [edge("e", "a", "ghost")]}, "missing node"),
        ({"nodes": [node("a")], "edges": [edge("e", "a", "a")]}, "itself"),
        ({"nodes": [node("a"), node("b")], "edges": [edge("e1", "a", "b"), edge("e2", "b", "a")]}, "cycle"),
        ({"nodes": [node("a"), node("b"), node("c")], "edges": [edge("e1", "a", "c"), edge("e2", "b", "c")]}, "two connections"),
        ({"nodes": [node("a", parent_id="g")]}, "group"),
        ({"nodes": [node("a"), node("b")], "edges": [edge("e", "a", "b"), edge("e", "b", "a")]}, "duplicate edge"),
    ],
)
def test_graph_rejects(graph, message):
    with pytest.raises(ValidationError, match=message):
        Graph.model_validate(graph)


def test_scene_output_takes_many_inputs():
    Graph.model_validate(
        {"nodes": [node("a", "surface"), node("b", "volume"), node("o", "scene_output")],
         "edges": [edge("e1", "a", "o"), edge("e2", "b", "o")]}
    )


def test_group_node():
    Graph.model_validate({"nodes": [node("g", "group"), node("a", parent_id="g")]})


def test_node_params_size_limit():
    with pytest.raises(ValidationError):
        Graph.model_validate({"nodes": [node("a", params={"x": "y" * 20_000})]})


@pytest.mark.asyncio
async def test_graph_saved_with_scene(client, project):
    graph = {"nodes": [node("d", "dataset", params={"dataset_id": 1})], "edges": []}
    res = await client.put(f"/projects/{project['id']}/scene", json={"scene": {"graph": graph}, "base_revision": 0})
    assert res.status_code == 200
    stored = (await client.get(f"/projects/{project['id']}")).json()["scene"]
    assert stored["graph"]["nodes"][0]["params"] == {"dataset_id": 1}


@pytest.mark.asyncio
async def test_source_node_on_objects(client, project, app, tmp_path):
    data = await ready(client, app, project["id"], "a.csv", CSV)
    obj = {"id": "o1", "name": "From graph", "type": "dataset", "source_node": "n1", "data": {"dataset_id": data["id"]}}
    res = await client.put(f"/projects/{project['id']}/scene", json={"scene": {"objects": [obj]}, "base_revision": 0})
    assert res.status_code == 200
