import numpy as np
import pytest
import pytest_asyncio
import pyvista as pv
from helpers import floats, ints, issue_codes, make_project, ready, vtk_bytes

TRUNCATED_LEGACY = b"# vtk DataFile Version 3.0\nx\nASCII\nDATASET POLYDATA\nPOINTS 3 float\n0 0"


@pytest_asyncio.fixture
async def project(client):
    """빈 프로젝트."""
    return await make_project(client)


def sphere() -> pv.PolyData:
    """높이 값이 있는 구."""
    mesh = pv.Sphere(theta_resolution=12, phi_resolution=8)
    mesh.clear_data()
    mesh.point_data["height"] = np.asarray(mesh.points)[:, 2].copy()
    mesh.cell_data["cell_id"] = np.arange(mesh.n_cells, dtype=float)
    return mesh


def voxel_grid() -> pv.UnstructuredGrid:
    """점 · 셀 값이 있는 비정형 격자."""
    grid = pv.ImageData(dimensions=(4, 4, 4), spacing=(0.5, 0.5, 0.5)).cast_to_unstructured_grid()
    grid.point_data["distance"] = np.linalg.norm(np.asarray(grid.points), axis=1)
    grid.cell_data["material"] = np.arange(grid.n_cells, dtype=float)
    return grid


@pytest.mark.asyncio
async def test_vtp_mesh(client, app, project, tmp_path):
    mesh = sphere()
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    assert data["status"] == "ready"
    meta = data["meta"]
    assert meta["vtk_type"] == "PolyData"
    assert meta["n_points"] == mesh.n_points
    assert meta["cell_types"] == {"polys": mesh.n_cells}
    assert [v["key"] for v in meta["variables"]] == ["point:height", "cell:cell_id"]
    display = data["display"]
    assert display["kind"] == "mesh"
    assert display["triangle_count"] == mesh.n_cells
    assert "display_outer_surface" not in issue_codes(data)


@pytest.mark.asyncio
async def test_mesh_positions_match_original(client, app, project, tmp_path):
    mesh = sphere()
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    raw = (await client.get(f"/datasets/{data['id']}/display/positions")).content
    points = floats(raw).reshape(-1, 3).astype(np.float64) + np.array(data["display"]["origin"])
    assert np.allclose(points, np.asarray(mesh.points), atol=1e-6)


@pytest.mark.asyncio
async def test_mesh_triangles_index_points(client, app, project, tmp_path):
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(sphere(), "vtp", tmp_path))
    res = await client.get(f"/datasets/{data['id']}/display/triangles")
    tris = ints(res.content).reshape(-1, 3)
    assert len(tris) == data["display"]["triangle_count"]
    assert tris.max() < data["display"]["point_count"]


@pytest.mark.asyncio
async def test_point_values_copied_exactly(client, app, project, tmp_path):
    mesh = sphere()
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    var = next(v for v in data["display"]["variables"] if v["name"] == "height")
    values = floats((await client.get(f"/datasets/{data['id']}/display/values/{var['index']}")).content)
    assert np.array_equal(values, np.asarray(mesh.point_data["height"]).astype(np.float32))


@pytest.mark.asyncio
async def test_cell_values_one_per_triangle(client, app, project, tmp_path):
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(sphere(), "vtp", tmp_path))
    var = next(v for v in data["display"]["variables"] if v["name"] == "cell_id")
    res = await client.get(f"/datasets/{data['id']}/display/values/{var['index']}")
    assert int(res.headers["x-svs-count"]) == data["display"]["triangle_count"]


@pytest.mark.asyncio
async def test_unstructured_grid_outer_surface(client, app, project, tmp_path):
    grid = voxel_grid()
    data = await ready(client, app, project["id"], "g.vtu", vtk_bytes(grid, "vtu", tmp_path))
    assert data["meta"]["vtk_type"] == "UnstructuredGrid"
    assert data["meta"]["cell_types"] == {"VOXEL": 27}
    assert data["display"]["kind"] == "mesh"
    assert "display_outer_surface" in issue_codes(data, "info")
    assert data["display"]["triangle_count"] == 6 * 9 * 2


@pytest.mark.asyncio
async def test_outer_surface_cell_values_come_from_boundary_cells(client, app, project, tmp_path):
    grid = voxel_grid()
    data = await ready(client, app, project["id"], "g.vtu", vtk_bytes(grid, "vtu", tmp_path))
    var = next(v for v in data["display"]["variables"] if v["name"] == "material")
    values = floats((await client.get(f"/datasets/{data['id']}/display/values/{var['index']}")).content)
    center_cell = 13
    assert center_cell not in values.tolist()
    assert set(values.tolist()) <= set(range(27))


@pytest.mark.asyncio
async def test_vti_image(client, app, project, tmp_path):
    image = pv.ImageData(dimensions=(3, 4, 5), spacing=(1.0, 2.0, 0.5), origin=(1.0, 0.0, -1.0))
    image.point_data["density"] = np.arange(image.n_points, dtype=float)
    data = await ready(client, app, project["id"], "i.vti", vtk_bytes(image, "vti", tmp_path))
    assert data["meta"]["vtk_type"] == "ImageData"
    assert data["meta"]["image"] == {"dimensions": [3, 4, 5], "spacing": [1.0, 2.0, 0.5], "origin": [1.0, 0.0, -1.0]}
    assert data["meta"]["bounds"] == [1.0, 3.0, 0.0, 6.0, -1.0, 1.0]
    assert data["display"]["kind"] == "mesh"


@pytest.mark.asyncio
async def test_legacy_ascii_vtk(client, app, project, tmp_path):
    data = await ready(client, app, project["id"], "s.vtk", vtk_bytes(sphere(), "vtk", tmp_path, binary=False))
    assert data["status"] == "ready"
    assert data["display"]["kind"] == "mesh"


@pytest.mark.asyncio
async def test_legacy_binary_vtk(client, app, project, tmp_path):
    data = await ready(client, app, project["id"], "g.vtk", vtk_bytes(voxel_grid(), "vtk", tmp_path))
    assert data["status"] == "ready"
    assert data["meta"]["vtk_type"] == "UnstructuredGrid"


@pytest.mark.asyncio
async def test_truncated_legacy_fails_instead_of_garbage(client, app, project):
    data = await ready(client, app, project["id"], "cut.vtk", TRUNCATED_LEGACY)
    assert data["status"] == "failed"
    assert data["meta"] is None
    assert data["report"]["steps"]["structure"] == "error"
    assert issue_codes(data, "error") == ["vtk_read_error"]


@pytest.mark.asyncio
async def test_xml_type_mismatch(client, app, project, tmp_path):
    content = vtk_bytes(sphere(), "vtp", tmp_path)
    data = await ready(client, app, project["id"], "renamed.vtu", content)
    assert data["status"] == "failed"
    assert data["report"]["steps"]["file"] == "error"
    assert issue_codes(data, "error") == ["vtk_type_mismatch"]


@pytest.mark.asyncio
async def test_not_a_vtk_file(client, app, project):
    data = await ready(client, app, project["id"], "fake.vtp", b"hello world")
    assert data["status"] == "failed"
    assert issue_codes(data, "error") == ["vtk_bad_header"]


@pytest.mark.asyncio
async def test_point_cloud_polydata(client, app, project, tmp_path):
    cloud = pv.PolyData(np.random.default_rng(0).random((50, 3)))
    cloud.point_data["v"] = np.arange(50, dtype=float)
    cloud.cell_data["c"] = np.arange(50, dtype=float)
    data = await ready(client, app, project["id"], "cloud.vtp", vtk_bytes(cloud, "vtp", tmp_path))
    assert data["display"]["kind"] == "points"
    assert data["display"]["point_count"] == 50
    assert [v["name"] for v in data["display"]["variables"]] == ["v"]
    assert "display_cell_values_hidden" in issue_codes(data, "info")


@pytest.mark.asyncio
async def test_lines_shown_as_points(client, app, project, tmp_path):
    line = pv.Line((0, 0, 0), (1, 0, 0), resolution=4)
    data = await ready(client, app, project["id"], "l.vtp", vtk_bytes(line, "vtp", tmp_path))
    assert data["display"]["kind"] == "points"
    assert "display_lines_as_points" in issue_codes(data, "info")


@pytest.mark.asyncio
async def test_vector_magnitude_and_components(client, app, project, tmp_path):
    mesh = pv.Plane(i_resolution=1, j_resolution=1)
    mesh.point_data["U"] = np.array([[3.0, 4.0, 0.0], [0.0, 0.0, 2.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    data = await ready(client, app, project["id"], "u.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    variable = next(v for v in data["meta"]["variables"] if v["name"] == "U")
    assert variable["components"] == 3
    assert variable["magnitude"] == {"min": 1.0, "max": 5.0}
    index = next(v["index"] for v in data["display"]["variables"] if v["name"] == "U")
    url = f"/datasets/{data['id']}/display/values/{index}"
    res = await client.get(url, params={"component": "magnitude"})
    assert floats(res.content).tolist() == [5.0, 2.0, 1.0, 1.0]
    assert res.headers["x-svs-method"].startswith("magnitude=sqrt")
    res = await client.get(url, params={"component": "1"})
    assert floats(res.content).tolist() == [4.0, 0.0, 0.0, 1.0]
    assert res.headers["x-svs-components"] == "1"
    full = await client.get(url)
    assert floats(full.content).reshape(-1, 3).shape == (4, 3)
    assert (await client.get(url, params={"component": "5"})).status_code == 422
    assert (await client.get(url, params={"component": "abc"})).status_code == 422


@pytest.mark.asyncio
async def test_nan_values_warned(client, app, project, tmp_path):
    mesh = sphere()
    values = np.asarray(mesh.point_data["height"]).copy()
    values[0] = np.nan
    mesh.point_data["height"] = values
    data = await ready(client, app, project["id"], "n.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    assert "values_nan" in issue_codes(data, "warning")


@pytest.mark.asyncio
async def test_time_value_field(client, app, project, tmp_path):
    mesh = sphere()
    mesh.field_data["TimeValue"] = [0.25]
    data = await ready(client, app, project["id"], "t.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    assert data["meta"]["time"]["source"] == "field:TimeValue"
    assert data["meta"]["time"]["min"] == 0.25
    assert "time_single_step" in issue_codes(data, "info")


@pytest.mark.asyncio
async def test_vtk_units_unknown(client, app, project, tmp_path):
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(sphere(), "vtp", tmp_path))
    assert set(issue_codes(data, "warning")) == {"units_missing", "length_unit_missing"}
    body = (await client.patch(f"/datasets/{data['id']}/units", json={"variables": {"point:height": "m"}})).json()
    assert body["meta"]["variables"][0]["unit"] == "m"


@pytest.mark.asyncio
async def test_mapping_only_for_csv(client, app, project, tmp_path):
    data = await ready(client, app, project["id"], "s.vtp", vtk_bytes(sphere(), "vtp", tmp_path))
    res = await client.put(f"/datasets/{data['id']}/mapping", json={"x": "a", "y": "b"})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "mapping_not_supported"


@pytest.mark.asyncio
async def test_degenerate_bounds_warned(client, app, project, tmp_path):
    flat = pv.PolyData(np.zeros((3, 3)))
    data = await ready(client, app, project["id"], "dot.vtp", vtk_bytes(flat, "vtp", tmp_path))
    assert "bounds_degenerate" in issue_codes(data, "warning")


@pytest.mark.asyncio
async def test_large_coordinates_keep_precision(client, app, project, tmp_path):
    """UTM 같은 큰 좌표도 origin 을 빼서 float32 로 옮기면 1mm 아래 오차."""
    mesh = sphere()
    mesh.points = np.asarray(mesh.points) + np.array([4_500_000.0, 5_300_000.0, 120.0])
    data = await ready(client, app, project["id"], "utm.vtp", vtk_bytes(mesh, "vtp", tmp_path))
    raw = (await client.get(f"/datasets/{data['id']}/display/positions")).content
    points = floats(raw).reshape(-1, 3).astype(np.float64) + np.array(data["display"]["origin"])
    assert np.abs(points - np.asarray(mesh.points)).max() < 1e-3
