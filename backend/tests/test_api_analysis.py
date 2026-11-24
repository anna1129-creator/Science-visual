import asyncio

import numpy as np
import pytest
import pytest_asyncio
import pyvista as pv
from helpers import floats, ints, make_project, ready, save_scene, vtk_bytes


def grid() -> pv.ImageData:
    """[-1,1]^3 격자: f = x, U = (1,0,0), 셀 id."""
    image = pv.ImageData(dimensions=(5, 5, 5), spacing=(0.5, 0.5, 0.5), origin=(-1, -1, -1))
    points = np.asarray(image.points)
    image.point_data["f"] = points[:, 0].copy()
    image.point_data["U"] = np.tile([1.0, 0.0, 0.0], (image.n_points, 1))
    image.cell_data["id"] = np.arange(image.n_cells, dtype=float)
    return image


@pytest_asyncio.fixture
async def data(client, app, tmp_path):
    """VTI 데이터 하나."""
    project = await make_project(client)
    dataset = await ready(client, app, project["id"], "g.vti", vtk_bytes(grid(), "vti", tmp_path))
    assert dataset["status"] == "ready"
    return {"project": project, "dataset": dataset}


async def analyze(client, app, dataset_id: int, params: dict) -> dict:
    """계산 요청 → 끝날 때까지."""
    res = await client.post(f"/datasets/{dataset_id}/analyses", json={"params": params})
    assert res.status_code in (200, 202), res.text
    await app.state.runner.drain()
    return (await client.get(f"/analyses/{res.json()['derivation']['id']}")).json()


@pytest.mark.asyncio
async def test_threshold_end_to_end(client, app, data):
    d = await analyze(client, app, data["dataset"]["id"], {"kind": "threshold", "variable": "cell:id", "lower": 0, "upper": 3})
    assert d["status"] == "ready"
    assert d["display"]["kind"] == "mesh"
    assert d["display"]["method"]["filter"] == "vtkThreshold"
    tris = ints((await client.get(f"/analyses/{d['id']}/display/triangles")).content)
    assert len(tris) == d["display"]["triangle_count"] * 3
    index = next(v["index"] for v in d["display"]["variables"] if v["key"] == "cell:id")
    values = floats((await client.get(f"/analyses/{d['id']}/display/values/{index}")).content)
    assert set(values.tolist()) <= {0.0, 1.0, 2.0, 3.0}


@pytest.mark.asyncio
async def test_same_request_reuses_result(client, app, data):
    params = {"kind": "contour", "variable": "point:f", "values": [0.25]}
    first = await analyze(client, app, data["dataset"]["id"], params)
    res = await client.post(f"/datasets/{data['dataset']['id']}/analyses", json={"params": params})
    assert res.status_code == 200
    assert res.json()["job"] is None
    assert res.json()["derivation"]["id"] == first["id"]


@pytest.mark.asyncio
async def test_same_request_at_once_computes_once(client, app, data):
    params = {"kind": "contour", "variable": "point:f", "values": [0.5]}
    url = f"/datasets/{data['dataset']['id']}/analyses"
    responses = await asyncio.gather(*(client.post(url, json={"params": params}) for _ in range(3)))
    assert sorted(r.status_code for r in responses) == [200, 200, 202]
    assert len({r.json()["derivation"]["id"] for r in responses}) == 1
    assert sum(r.json()["job"] is not None for r in responses) == 1
    await app.state.runner.drain()


@pytest.mark.asyncio
async def test_contour_positions_on_isovalue(client, app, data):
    d = await analyze(client, app, data["dataset"]["id"], {"kind": "contour", "variable": "point:f", "values": [0.25]})
    points = floats((await client.get(f"/analyses/{d['id']}/display/positions")).content).reshape(-1, 3)
    points = points + np.array(d["display"]["origin"])
    assert np.allclose(points[:, 0], 0.25, atol=1e-6)


@pytest.mark.asyncio
async def test_slice(client, app, data):
    d = await analyze(client, app, data["dataset"]["id"], {"kind": "slice", "origin": [0, 0, 0.1], "normal": [0, 0, 1]})
    assert d["display"]["kind"] == "mesh"
    assert "interpolated" in d["display"]["method"]["values"]


@pytest.mark.asyncio
async def test_streamlines_lines(client, app, data):
    params = {
        "kind": "streamlines", "vector": "point:U", "direction": "both",
        "seed": {"kind": "sphere", "center": [0, 0, 0], "radius": 0.3, "count": 5},
    }
    d = await analyze(client, app, data["dataset"]["id"], params)
    assert d["display"]["kind"] == "lines"
    segments = ints((await client.get(f"/analyses/{d['id']}/display/segments")).content).reshape(-1, 2)
    assert len(segments) == d["display"]["segment_count"] > 0
    assert segments.max() < d["display"]["point_count"]
    assert d["display"]["method"]["seed"]["rng_seed"] == 0


@pytest.mark.asyncio
async def test_glyphs(client, app, data):
    d = await analyze(client, app, data["dataset"]["id"], {"kind": "glyphs", "vector": "point:U", "max_count": 40})
    assert d["display"]["kind"] == "glyphs"
    assert d["display"]["stride"] == 4
    assert d["display"]["points_total"] == 125
    vectors = floats((await client.get(f"/analyses/{d['id']}/display/values/0")).content).reshape(-1, 3)
    assert np.allclose(vectors, [1, 0, 0])
    assert "analysis_sampled" in [i["code"] for i in d["issues"]]


@pytest.mark.asyncio
async def test_volume(client, app, data):
    d = await analyze(client, app, data["dataset"]["id"], {"kind": "volume", "variable": "point:f"})
    assert d["display"]["kind"] == "volume"
    assert d["display"]["volume"]["dimensions"] == [5, 5, 5]
    res = await client.get(f"/analyses/{d['id']}/display/volume")
    assert res.headers["x-svs-dimensions"] == "5x5x5"
    values = floats(res.content)
    assert np.allclose(values, np.asarray(grid().point_data["f"]))


@pytest.mark.asyncio
async def test_empty_result(client, app, data):
    d = await analyze(client, app, data["dataset"]["id"], {"kind": "contour", "variable": "point:f", "values": [9]})
    assert d["status"] == "ready"
    assert d["display"]["kind"] == "empty"
    assert "analysis_empty" in [i["code"] for i in d["issues"]]
    assert (await client.get(f"/analyses/{d['id']}/display/positions")).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "params, code",
    [
        ({"kind": "contour", "variable": "cell:id", "values": [1]}, "analysis_needs_point_data"),
        ({"kind": "glyphs", "vector": "point:f"}, "analysis_needs_vector"),
        ({"kind": "threshold", "variable": "point:nope", "lower": 0, "upper": 1}, "unknown_variable"),
        ({"kind": "threshold", "variable": "point:f", "component": 2, "lower": 0, "upper": 1}, "component_out_of_range"),
        (
            {"kind": "streamlines", "vector": "point:f", "seed": {"kind": "line", "start": [0, 0, 0], "end": [0, 1, 0], "count": 2}},
            "analysis_needs_vector",
        ),
    ],
)
async def test_rejected_params(client, data, params, code):
    res = await client.post(f"/datasets/{data['dataset']['id']}/analyses", json={"params": params})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == code


@pytest.mark.asyncio
async def test_volume_needs_image(client, app, tmp_path):
    project = await make_project(client)
    mesh = grid().cast_to_unstructured_grid()
    dataset = await ready(client, app, project["id"], "g.vtu", vtk_bytes(mesh, "vtu", tmp_path))
    res = await client.post(f"/datasets/{dataset['id']}/analyses", json={"params": {"kind": "volume", "variable": "point:f"}})
    assert res.json()["detail"]["code"] == "analysis_needs_image"


@pytest.mark.asyncio
async def test_csv_not_analyzable(client, app):
    project = await make_project(client)
    dataset = await ready(client, app, project["id"], "a.csv", b"x,y,z,f\n0,0,0,1\n")
    res = await client.post(
        f"/datasets/{dataset['id']}/analyses", json={"params": {"kind": "threshold", "variable": "point:f", "lower": 0, "upper": 1}}
    )
    assert res.json()["detail"]["code"] == "analysis_needs_vtk"


@pytest.mark.asyncio
async def test_job_is_listed(client, app, data):
    await analyze(client, app, data["dataset"]["id"], {"kind": "slice", "origin": [0, 0, 0], "normal": [1, 0, 0]})
    jobs = (await client.get("/jobs", params={"project_id": data["project"]["id"]})).json()
    assert jobs[0]["kind"] == "analysis"
    assert jobs[0]["steps"] == ["load", "compute", "prepare"]
    assert jobs[0]["status"] == "succeeded"


@pytest.mark.asyncio
async def test_unknown_analysis(client):
    assert (await client.get("/analyses/999")).status_code == 404


@pytest.mark.asyncio
async def test_analysis_object_in_scene(client, app, data):
    dataset_id = data["dataset"]["id"]
    obj = {
        "id": "a1", "name": "Iso", "type": "analysis",
        "analysis": {"dataset_id": dataset_id, "params": {"kind": "contour", "variable": "point:f", "values": [0]}},
        "data": {"dataset_id": dataset_id, "variable": "point:isovalue"},
    }
    saved = await save_scene(client, data["project"], [obj])
    assert saved["scene_revision"] == 1
    stored = (await client.get(f"/projects/{data['project']['id']}")).json()
    assert stored["scene"]["objects"][0]["analysis"]["params"]["kind"] == "contour"


@pytest.mark.asyncio
async def test_analysis_object_must_match_dataset(client, data):
    obj = {
        "id": "a1", "name": "Iso", "type": "analysis",
        "analysis": {"dataset_id": data["dataset"]["id"], "params": {"kind": "slice", "origin": [0, 0, 0], "normal": [1, 0, 0]}},
        "data": {"dataset_id": data["dataset"]["id"] + 1},
    }
    res = await client.put(
        f"/projects/{data['project']['id']}/scene", json={"scene": {"objects": [obj]}, "base_revision": 0}
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_deleting_dataset_removes_analyses(client, app, data):
    d = await analyze(client, app, data["dataset"]["id"], {"kind": "slice", "origin": [0, 0, 0], "normal": [1, 0, 0]})
    assert (await client.delete(f"/datasets/{data['dataset']['id']}")).status_code == 204
    assert (await client.get(f"/analyses/{d['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_recover_fails_running_analysis(app):
    from app.analysis.models import Derivation
    from app.main import recover

    async with app.state.db.sessions() as session:
        session.add(Derivation(project_id=1, dataset_id=1, kind="slice", params={}, params_hash="x", source_sha256="0" * 64, issues=[]))
        await session.commit()
    await recover(app.state.db)
    async with app.state.db.sessions() as session:
        row = await session.get(Derivation, 1)
    assert row.status == "failed"
    assert row.error["code"] == "server_restarted"
