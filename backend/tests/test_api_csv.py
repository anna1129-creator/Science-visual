import numpy as np
import pytest
import pytest_asyncio
from helpers import dataset_object, floats, issue_codes, make_project, ready, save_scene, upload

CSV = b"x [m],y [m],z [m],pressure [Pa],T\n0,0,0,101325,300\n1,0,0,101300,301\n0,1,0,101200,302\n0,0,1,,303\n"


@pytest_asyncio.fixture
async def project(client):
    """빈 프로젝트."""
    return await make_project(client)


@pytest.mark.asyncio
async def test_upload_starts_job(client, project):
    started = await upload(client, project["id"], "flow.csv", CSV)
    assert started["dataset"]["status"] == "processing"
    assert started["job"]["kind"] == "validate"
    assert started["job"]["steps"] == ["file", "structure", "variables", "units", "time", "preview"]


@pytest.mark.asyncio
async def test_csv_ready_with_meta(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    assert data["status"] == "ready"
    assert data["is_sample"] is False
    meta = data["meta"]
    assert meta["row_count"] == 4
    assert meta["n_points"] == 4
    assert meta["bounds"] == [0, 1, 0, 1, 0, 1]
    assert meta["coordinates"]["columns"] == {"x": "x", "y": "y", "z": "z"}
    assert meta["coordinates"]["length_unit"] == "m"
    assert meta["coordinates"]["length_unit_source"] == "header"
    pressure = next(v for v in meta["variables"] if v["name"] == "pressure")
    assert pressure["unit"] == "Pa"
    assert pressure["min"] == [101200.0]
    assert pressure["empty_count"] == 1
    assert data["report"]["steps"] == {
        "file": "ok", "structure": "ok", "variables": "ok", "units": "warning", "time": "ok", "preview": "ok",
    }
    assert issue_codes(data) == ["units_missing"]


@pytest.mark.asyncio
async def test_job_succeeds_with_full_progress(client, app, project):
    started = await upload(client, project["id"], "flow.csv", CSV)
    await app.state.runner.drain()
    job = (await client.get(f"/jobs/{started['job']['id']}")).json()
    assert job["status"] == "succeeded"
    assert job["progress"] == 1.0


@pytest.mark.asyncio
async def test_display_points_and_values(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    display = data["display"]
    assert display["kind"] == "points"
    assert display["point_count"] == 4
    assert display["precision"] == "float32"
    assert display["source_sha256"] == data["sha256"]
    res = await client.get(f"/datasets/{data['id']}/display/positions")
    assert res.headers["x-svs-count"] == "4"
    points = floats(res.content).reshape(-1, 3) + np.array(display["origin"])
    assert np.allclose(points, [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    var = next(v for v in display["variables"] if v["name"] == "pressure")
    values = floats((await client.get(f"/datasets/{data['id']}/display/values/{var['index']}")).content)
    assert values[:3].tolist() == [101325, 101300, 101200]
    assert np.isnan(values[3])


@pytest.mark.asyncio
async def test_triangles_not_available_for_points(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    res = await client.get(f"/datasets/{data['id']}/display/triangles")
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_unknown_variable_index(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    res = await client.get(f"/datasets/{data['id']}/display/values/99")
    assert res.json()["detail"]["code"] == "variable_not_displayed"


@pytest.mark.asyncio
async def test_magnitude_needs_vector(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    res = await client.get(f"/datasets/{data['id']}/display/values/0", params={"component": "magnitude"})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_rows_with_missing_coordinates_skipped(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", b"x,y,z\n0,0,0\n,1,1\n2,2,2\n")
    assert data["display"]["point_count"] == 2
    assert data["display"]["skipped"] == 1
    assert "display_rows_skipped" in issue_codes(data, "warning")


@pytest.mark.asyncio
async def test_planar_csv(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", b"x,y,v\n0,0,1\n1,1,2\n")
    assert data["meta"]["coordinates"]["planar"] is True
    assert data["display"]["planar"] is True
    assert "csv_planar" in issue_codes(data, "info")
    points = floats((await client.get(f"/datasets/{data['id']}/display/positions")).content).reshape(-1, 3)
    assert np.all(points[:, 2] + data["display"]["origin"][2] == 0)


@pytest.mark.asyncio
async def test_sampling_over_limit(client, app, project):
    rows = "\n".join(f"{i},0,0" for i in range(2500))
    data = await ready(client, app, project["id"], "big.csv", f"x,y,z\n{rows}\n".encode())
    display = data["display"]
    assert display["stride"] == 3
    assert display["points_total"] == 2500
    assert display["point_count"] == 834
    assert "display_sampled" in issue_codes(data, "info")
    assert data["meta"]["variables"][0]["max"] == [2499.0]


TIMED = b"x,y,z,time,v\n0,0,0,0.5,3\n0,0,0,0.0,1\n1,0,0,0.0,2\n1,0,0,0.5,4\n2,0,0,1.0,5\n"


@pytest.mark.asyncio
async def test_multiple_times_each_selectable(client, app, project):
    data = await ready(client, app, project["id"], "t.csv", TIMED)
    assert data["meta"]["time"] == {
        "source": "column:time", "chosen_by": "detected", "column": "time", "distinct": 3, "min": 0.0, "max": 1.0,
        "values": [0.0, 0.5, 1.0],
    }
    steps = data["display"]["time_steps"]
    assert steps == {"column": "time", "values": [0.0, 0.5, 1.0], "counts": [2, 2, 1], "totals": [2, 2, 1]}
    assert "time_multiple_values" in issue_codes(data, "info")
    v = next(x["index"] for x in data["display"]["variables"] if x["name"] == "v")
    got = []
    for step in range(3):
        values = await client.get(f"/datasets/{data['id']}/display/values/{v}", params={"time_index": step})
        got.append(floats(values.content).tolist())
    assert got == [[1, 2], [3, 4], [5]]


@pytest.mark.asyncio
async def test_time_positions_match_rows(client, app, project):
    data = await ready(client, app, project["id"], "t.csv", TIMED)
    res = await client.get(f"/datasets/{data['id']}/display/positions", params={"time_index": 2})
    points = floats(res.content).reshape(-1, 3) + np.array(data["display"]["origin"])
    assert points.tolist() == [[2, 0, 0]]
    assert res.headers["x-svs-count"] == "1"


@pytest.mark.asyncio
async def test_time_index_out_of_range(client, app, project):
    data = await ready(client, app, project["id"], "t.csv", TIMED)
    res = await client.get(f"/datasets/{data['id']}/display/positions", params={"time_index": 3})
    assert res.status_code == 422
    assert res.json()["detail"] == {"code": "time_index_out_of_range", "params": {"time_index": 3, "steps": 3}}


@pytest.mark.asyncio
async def test_time_index_without_time(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", b"x,y,z\n0,0,0\n")
    assert (await client.get(f"/datasets/{data['id']}/display/positions", params={"time_index": 1})).status_code == 422
    assert (await client.get(f"/datasets/{data['id']}/display/positions", params={"time_index": 0})).status_code == 200


@pytest.mark.asyncio
async def test_rows_without_time_are_reported(client, app, project):
    content = b"x,y,z,time\n0,0,0,0\n1,0,0,\n2,0,0,1\n"
    data = await ready(client, app, project["id"], "t.csv", content)
    assert "display_rows_no_time" in issue_codes(data, "warning")
    assert data["display"]["time_steps"]["counts"] == [1, 1]


@pytest.mark.asyncio
async def test_time_sampling_per_step(client, app, project):
    rows = [f"{i},0,0,0" for i in range(2500)] + [f"{i},0,0,1" for i in range(10)]
    data = await ready(client, app, project["id"], "t.csv", ("x,y,z,time\n" + "\n".join(rows) + "\n").encode())
    steps = data["display"]["time_steps"]
    assert data["display"]["stride"] == 3
    assert steps["totals"] == [2500, 10]
    assert steps["counts"] == [834, 4]


@pytest.mark.asyncio
async def test_step_ranks():
    import numpy as np_

    from app.datasets.csv_steps import step_ranks

    assert step_ranks(np_.array([1, 0, 1, 0, 1])).tolist() == [0, 0, 1, 1, 2]


@pytest.mark.asyncio
async def test_capital_t_is_not_time(client, app, project):
    """대문자 T 는 보통 온도. 시간으로 보고 점을 거르면 안 된다."""
    data = await ready(client, app, project["id"], "t.csv", b"x,y,z,T\n0,0,0,300\n1,0,0,301\n")
    assert data["meta"]["time"] is None
    assert data["display"]["point_count"] == 2


@pytest.mark.asyncio
async def test_user_can_turn_off_detected_time(client, app, project):
    content = b"x,y,z,time\n0,0,0,0\n1,0,0,1\n"
    data = await ready(client, app, project["id"], "t.csv", content)
    assert data["display"]["point_count"] == 1
    await client.put(f"/datasets/{data['id']}/mapping", json={"x": "x", "y": "y", "z": "z", "time": None})
    await app.state.runner.drain()
    fixed = (await client.get(f"/datasets/{data['id']}")).json()
    assert fixed["meta"]["time"] is None
    assert fixed["display"]["time_steps"] is None
    assert fixed["display"]["point_count"] == 2


@pytest.mark.asyncio
async def test_user_can_choose_time_column(client, app, project):
    content = b"x,y,z,step_no\n0,0,0,0\n1,0,0,1\n"
    data = await ready(client, app, project["id"], "t.csv", content)
    await client.put(f"/datasets/{data['id']}/mapping", json={"x": "x", "y": "y", "z": "z", "time": "step_no"})
    await app.state.runner.drain()
    fixed = (await client.get(f"/datasets/{data['id']}")).json()
    assert fixed["meta"]["time"]["chosen_by"] == "user"
    assert fixed["display"]["time_steps"]["column"] == "step_no"


@pytest.mark.asyncio
async def test_single_time_value(client, app, project):
    data = await ready(client, app, project["id"], "t.csv", b"x,y,t\n0,0,1.5\n1,1,1.5\n")
    assert data["display"]["time_steps"] is None
    assert "time_single_value" in issue_codes(data, "info")


@pytest.mark.asyncio
async def test_no_coordinates_then_mapping(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", b"a,b,c\n0,0,5\n1,1,6\n")
    assert data["status"] == "ready"
    assert data["display"]["kind"] == "none"
    assert "csv_no_coordinates" in issue_codes(data, "warning")
    res = await client.put(f"/datasets/{data['id']}/mapping", json={"x": "a", "y": "b"})
    assert res.status_code == 202
    await app.state.runner.drain()
    mapped = (await client.get(f"/datasets/{data['id']}")).json()
    assert mapped["display"]["kind"] == "points"
    assert mapped["meta"]["coordinates"]["source"] == "user"
    assert mapped["mapping"] == {"x": "a", "y": "b", "z": None, "time": None}
    kinds = [e["kind"] for e in (await client.get(f"/datasets/{data['id']}/events")).json()]
    assert kinds.count("validated") == 2
    assert "mapping_changed" in kinds


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body, code",
    [
        ({"x": "a", "y": "label"}, "mapping_column_invalid"),
        ({"x": "a", "y": "zz"}, "mapping_column_invalid"),
        ({"x": "a", "y": "a"}, "mapping_duplicate"),
    ],
)
async def test_mapping_errors(client, app, project, body, code):
    data = await ready(client, app, project["id"], "a.csv", b"a,b,label\n0,0,q\n")
    res = await client.put(f"/datasets/{data['id']}/mapping", json=body)
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == code


@pytest.mark.asyncio
async def test_units_patch_records_and_refreshes(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    res = await client.patch(f"/datasets/{data['id']}/units", json={"variables": {"point:T": "K"}})
    assert res.status_code == 200
    body = res.json()
    t = next(v for v in body["meta"]["variables"] if v["name"] == "T")
    assert (t["unit"], t["unit_source"]) == ("K", "user")
    assert t["max"] == [303.0]
    assert "units_missing" not in issue_codes(body)
    assert body["report"]["steps"]["units"] == "ok"
    events = (await client.get(f"/datasets/{data['id']}/events")).json()
    assert events[-1]["kind"] == "unit_changed"
    assert events[-1]["detail"] == {"key": "point:T", "old": None, "new": "K"}


@pytest.mark.asyncio
async def test_units_clear(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    body = (await client.patch(f"/datasets/{data['id']}/units", json={"variables": {"point:pressure": None}})).json()
    pressure = next(v for v in body["meta"]["variables"] if v["name"] == "pressure")
    assert pressure["unit"] is None
    assert pressure["unit_source"] is None


@pytest.mark.asyncio
async def test_length_unit_patch(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", b"x,y,z\n0,0,0\n")
    assert "length_unit_missing" in issue_codes(data)
    body = (await client.patch(f"/datasets/{data['id']}/units", json={"length_unit": "mm"})).json()
    assert body["meta"]["coordinates"]["length_unit"] == "mm"
    assert body["meta"]["coordinates"]["length_unit_source"] == "user"
    assert "length_unit_missing" not in issue_codes(body)


@pytest.mark.asyncio
async def test_units_patch_unknown_key(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    res = await client.patch(f"/datasets/{data['id']}/units", json={"variables": {"point:nope": "m"}})
    assert res.status_code == 422
    assert res.json()["detail"] == {"code": "unknown_variable", "params": {"keys": ["point:nope"]}}


@pytest.mark.asyncio
@pytest.mark.parametrize("unit", ["", "x" * 33, "<b>", "a\nb"])
async def test_units_patch_rejects_bad_text(client, app, project, unit):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    res = await client.patch(f"/datasets/{data['id']}/units", json={"variables": {"point:T": unit}})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_coordinate_units_differ(client, app, project):
    data = await ready(client, app, project["id"], "a.csv", b"x [m],y [mm],z [m]\n0,0,0\n")
    assert data["meta"]["coordinates"]["units_differ"] == ["m", "mm"]
    assert "coordinate_units_differ" in issue_codes(data, "warning")


@pytest.mark.asyncio
async def test_preview_rows(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    body = (await client.get(f"/datasets/{data['id']}/preview")).json()
    assert body["columns"] == ["x [m]", "y [m]", "z [m]", "pressure [Pa]", "T"]
    assert body["rows"][3] == ["0", "0", "1", "", "303"]
    assert body["truncated"] is False


@pytest.mark.asyncio
async def test_preview_truncated(client, app, project):
    rows = "\n".join(f"{i},0,0" for i in range(30))
    data = await ready(client, app, project["id"], "a.csv", f"x,y,z\n{rows}\n".encode())
    body = (await client.get(f"/datasets/{data['id']}/preview")).json()
    assert len(body["rows"]) == 20
    assert body["truncated"] is True


@pytest.mark.asyncio
async def test_original_download_is_identical(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    res = await client.get(f"/datasets/{data['id']}/original")
    assert res.content == CSV
    assert "flow.csv" in res.headers["content-disposition"]


@pytest.mark.asyncio
async def test_cp949_file(client, app, project):
    content = "x,y,z,온도\n0,0,0,1\n".encode("cp949")
    data = await ready(client, app, project["id"], "kor.csv", content)
    assert data["meta"]["encoding"] == "cp949"
    assert data["meta"]["variables"][-1]["name"] == "온도"
    assert "csv_encoding_detected" in issue_codes(data, "info")


@pytest.mark.asyncio
async def test_semicolon_file(client, app, project):
    data = await ready(client, app, project["id"], "eu.csv", b"x;y;z\n0;0;0\n1;1;1\n")
    assert data["meta"]["delimiter"] == ";"
    assert data["display"]["point_count"] == 2


@pytest.mark.asyncio
async def test_failed_validation_report(client, app, project):
    data = await ready(client, app, project["id"], "dup.csv", b"x,x,y\n1,2,3\n")
    assert data["status"] == "failed"
    assert data["display"] is None
    assert data["report"]["steps"]["structure"] == "error"
    assert data["report"]["steps"]["variables"] == "pending"
    errors = [i for i in data["report"]["issues"] if i["level"] == "error"]
    assert errors == [{"level": "error", "code": "csv_duplicate_columns", "params": {"names": ["x"]}}]
    res = await client.get(f"/datasets/{data['id']}/display/positions")
    assert res.status_code == 409


@pytest.mark.asyncio
async def test_unsupported_format(client, project):
    res = await client.post(f"/projects/{project['id']}/datasets", files={"file": ("a.stl", b"solid")})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "unsupported_format"
    assert res.json()["detail"]["params"]["ext"] == "stl"


@pytest.mark.asyncio
async def test_empty_file(client, app, project):
    res = await client.post(f"/projects/{project['id']}/datasets", files={"file": ("a.csv", b"")})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "file_empty"
    assert [p for p in (app.state.storage.root / "originals").rglob("*") if p.is_file()] == []


@pytest.mark.asyncio
async def test_too_large(client, project):
    res = await client.post(f"/projects/{project['id']}/datasets", files={"file": ("a.csv", b"x" * (5 * 1024 * 1024 + 1))})
    assert res.status_code == 413
    assert res.json()["detail"] == {"code": "file_too_large", "params": {"max_mb": 5}}


@pytest.mark.asyncio
async def test_upload_to_missing_project(client):
    res = await client.post("/projects/999/datasets", files={"file": ("a.csv", CSV)})
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_filename_path_is_stripped(client, app, project):
    data = await ready(client, app, project["id"], "..\\..\\secret\\flow.CSV", CSV)
    assert data["filename"] == "flow.CSV"
    assert data["format"] == "csv"


@pytest.mark.asyncio
async def test_delete_dataset_in_use(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    await save_scene(client, project, [dataset_object(data["id"], name="Flow points")])
    res = await client.delete(f"/datasets/{data['id']}")
    assert res.status_code == 409
    assert res.json()["detail"] == {"code": "dataset_in_use", "params": {"objects": ["Flow points"]}}


@pytest.mark.asyncio
async def test_delete_dataset_removes_files(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    storage = app.state.storage
    assert storage.display_path(data["id"]).exists()
    assert (await client.delete(f"/datasets/{data['id']}")).status_code == 204
    assert not storage.has_original(data["sha256"])
    assert not (storage.root / "derived" / str(data["id"])).exists()
    assert (await client.get(f"/datasets/{data['id']}/events")).status_code == 404


@pytest.mark.asyncio
async def test_same_file_twice_shares_original(client, app, project):
    first = await ready(client, app, project["id"], "a.csv", CSV)
    second = await ready(client, app, project["id"], "b.csv", CSV)
    assert first["sha256"] == second["sha256"]
    await client.delete(f"/datasets/{first['id']}")
    assert app.state.storage.has_original(second["sha256"])


@pytest.mark.asyncio
async def test_events_order(client, app, project):
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    kinds = [e["kind"] for e in (await client.get(f"/datasets/{data['id']}/events")).json()]
    assert kinds == ["uploaded", "validated", "display_derived"]


@pytest.mark.asyncio
async def test_list_datasets(client, app, project):
    await ready(client, app, project["id"], "a.csv", CSV)
    await ready(client, app, project["id"], "b.csv", b"x,y\n1,2\n")
    names = [d["filename"] for d in (await client.get(f"/projects/{project['id']}/datasets")).json()]
    assert names == ["a.csv", "b.csv"]


@pytest.mark.asyncio
async def test_preview_not_for_vtk(client, app, project, tmp_path):
    import pyvista as pv
    from helpers import vtk_bytes

    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(pv.Sphere(), "vtp", tmp_path))
    res = await client.get(f"/datasets/{data['id']}/preview")
    assert res.status_code == 422
