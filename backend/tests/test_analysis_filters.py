import numpy as np
import pytest
import pyvista as pv
from pydantic import TypeAdapter, ValidationError

from app.analysis import convert, filters
from app.analysis.params import AnalysisParams, params_hash
from app.datasets.issues import DataError

PARAMS = TypeAdapter(AnalysisParams)


def p(**kw):
    """계산 설정 하나."""
    return PARAMS.validate_python(kw)


def cube_grid(n: int = 5) -> pv.ImageData:
    """[-1,1]^3 격자. f = x (점), id = 셀 번호, U = (1, 0, 0)."""
    grid = pv.ImageData(dimensions=(n, n, n), spacing=(2 / (n - 1),) * 3, origin=(-1, -1, -1))
    points = np.asarray(grid.points)
    grid.point_data["f"] = points[:, 0].copy()
    grid.point_data["U"] = np.tile([1.0, 0.0, 0.0], (grid.n_points, 1))
    grid.point_data["W"] = np.column_stack([points[:, 0], np.zeros(len(points)), np.zeros(len(points))])
    grid.cell_data["id"] = np.arange(grid.n_cells, dtype=float)
    return grid


def test_params_validation():
    with pytest.raises(ValidationError):
        p(kind="threshold", variable="point:f", lower=2, upper=1)
    with pytest.raises(ValidationError):
        p(kind="slice", origin=[0, 0, 0], normal=[0, 0, 0])
    with pytest.raises(ValidationError):
        p(kind="contour", variable="f", values=[0])
    with pytest.raises(ValidationError):
        p(kind="contour", variable="point:f", values=[])
    with pytest.raises(ValidationError):
        p(kind="streamlines", vector="point:U", seed={"kind": "sphere", "center": [0, 0, 0], "radius": 0, "count": 5})
    with pytest.raises(ValidationError):
        p(kind="unknown")


def test_contour_values_sorted_unique():
    assert p(kind="contour", variable="point:f", values=[0.5, -0.5, 0.5]).values == [-0.5, 0.5]


def test_params_hash_stable_and_distinct():
    a = p(kind="contour", variable="point:f", values=[0.5, 0.1])
    b = p(kind="contour", variable="point:f", values=[0.1, 0.5])
    c = p(kind="contour", variable="point:f", values=[0.2])
    assert params_hash(a) == params_hash(b)
    assert params_hash(a) != params_hash(c)


def test_scalar_values_component_and_magnitude():
    grid = cube_grid()
    values, how = filters.scalar_values(grid, "point:W", None)
    assert how.startswith("magnitude")
    assert np.allclose(values, np.abs(np.asarray(grid.points)[:, 0]))
    values, how = filters.scalar_values(grid, "point:W", 0)
    assert how == "component 0"
    with pytest.raises(DataError):
        filters.scalar_values(grid, "point:W", 5)
    with pytest.raises(DataError):
        filters.scalar_values(grid, "point:f", 1)
    with pytest.raises(DataError) as err:
        filters.scalar_values(grid, "point:nope", None)
    assert err.value.code == "analysis_variable_missing"


def test_with_scalar_leaves_original_untouched():
    grid = cube_grid()
    filters.with_scalar(grid, "point:f", None)
    assert filters.SCALAR not in grid.point_data.keys()


def test_threshold_cell_values_exact():
    grid = cube_grid()
    result, method = filters.threshold(grid, p(kind="threshold", variable="cell:id", lower=0, upper=9))
    assert result.n_cells == 10
    assert sorted(np.asarray(result.cell_data["id"]).tolist()) == list(range(10))
    assert method["filter"] == "vtkThreshold"
    assert "no interpolation" in method["values"]
    assert filters.SCALAR not in result.cell_data.keys()


def test_threshold_point_rule_all_points():
    grid = cube_grid()
    result, method = filters.threshold(grid, p(kind="threshold", variable="point:f", lower=0, upper=1))
    xs = np.asarray(result.points)[:, 0]
    assert xs.min() >= 0
    assert result.n_cells == 2 * 4 * 4
    assert "all its points" in method["rule"]


def test_contour_isosurface_lies_on_value():
    grid = cube_grid()
    result, method = filters.contour(grid, p(kind="contour", variable="point:f", values=[0.25]))
    assert result.n_points > 0
    assert np.allclose(np.asarray(result.points)[:, 0], 0.25)
    assert np.allclose(np.asarray(result.point_data["isovalue"]), 0.25)
    assert "interpolated" in method["values"]


def test_contour_needs_point_data():
    with pytest.raises(DataError) as err:
        filters.contour(cube_grid(), p(kind="contour", variable="cell:id", values=[1]))
    assert err.value.code == "analysis_needs_point_data"


def test_contour_outside_range_is_empty():
    result, _ = filters.contour(cube_grid(), p(kind="contour", variable="point:f", values=[5]))
    assert result.n_points == 0


def test_slice_plane_values():
    grid = cube_grid()
    result, method = filters.slice_plane(grid, p(kind="slice", origin=[0.3, 0, 0], normal=[2, 0, 0]))
    assert np.allclose(np.asarray(result.points)[:, 0], 0.3)
    assert np.allclose(np.asarray(result.point_data["f"]), 0.3)
    assert method["normal"] == [1.0, 0.0, 0.0]


def test_seed_points_deterministic_and_inside():
    seed = p(kind="streamlines", vector="point:U", seed={"kind": "sphere", "center": [1, 2, 3], "radius": 0.5, "count": 200}).seed
    a, b = filters.seed_points(seed), filters.seed_points(seed)
    assert np.array_equal(a, b)
    assert (np.linalg.norm(a - [1, 2, 3], axis=1) <= 0.5 + 1e-12).all()


def test_seed_line():
    seed = p(kind="streamlines", vector="point:U", seed={"kind": "line", "start": [0, 0, 0], "end": [0, 1, 0], "count": 3}).seed
    assert filters.seed_points(seed).tolist() == [[0, 0, 0], [0, 0.5, 0], [0, 1, 0]]


def test_streamlines_follow_uniform_field():
    grid = cube_grid()
    params = p(
        kind="streamlines", vector="point:U", direction="forward",
        seed={"kind": "line", "start": [-0.9, -0.5, 0], "end": [-0.9, 0.5, 0], "count": 3},
    )
    result, method = filters.streamlines(grid, params)
    assert result.GetNumberOfLines() == 3
    points = np.asarray(result.points)
    assert np.allclose(points[:, 2], 0, atol=1e-9)
    assert sorted(set(np.round(points[:, 1], 6).tolist())) == [-0.5, 0.0, 0.5]
    assert points[:, 0].max() > 0.8
    assert (np.diff(points[:5, 0]) > 0).all()
    assert method["integrator"] == "RK4"
    assert method["seed"]["rng_seed"] is None


def test_streamlines_need_point_vector():
    grid = cube_grid()
    with pytest.raises(DataError) as err:
        filters.streamlines(grid, p(kind="streamlines", vector="point:f", seed={"kind": "line", "start": [0, 0, 0], "end": [0, 1, 0], "count": 2}))
    assert err.value.code == "analysis_needs_vector"


def test_glyph_points_stride_and_exact_values():
    grid = cube_grid()
    result, method = filters.glyph_points(grid, p(kind="glyphs", vector="point:W", max_count=50))
    assert result["total"] == grid.n_points
    assert result["stride"] == 3
    assert np.allclose(result["vectors"][:, 0], result["positions"][:, 0])
    assert method["positions"] == "original points"


def test_glyph_cell_vectors_use_cell_centers():
    grid = cube_grid(3)
    grid.cell_data["C"] = np.tile([0.0, 1.0, 0.0], (grid.n_cells, 1))
    result, method = filters.glyph_points(grid, p(kind="glyphs", vector="cell:C"))
    assert len(result["positions"]) == grid.n_cells
    assert "cell centers" in method["positions"]


def test_volume_grid_order_and_stride():
    grid = cube_grid(4)
    result, method = filters.volume_grid(grid, p(kind="volume", variable="point:f"), max_voxels=1000)
    assert result["dimensions"] == [4, 4, 4]
    assert np.array_equal(result["values"], np.asarray(grid.point_data["f"]))
    small, _ = filters.volume_grid(grid, p(kind="volume", variable="point:f"), max_voxels=10)
    assert small["stride"] == 2
    assert small["dimensions"] == [2, 2, 2]
    assert small["spacing"] == [grid.spacing[0] * 2] * 3
    assert method["values"].startswith("copied")


def test_volume_cell_data_grid():
    grid = cube_grid(4)
    result, _ = filters.volume_grid(grid, p(kind="volume", variable="cell:id"), max_voxels=1000)
    assert result["dimensions"] == [3, 3, 3]
    assert result["origin"][0] == pytest.approx(-1 + grid.spacing[0] / 2)


def test_volume_needs_image():
    mesh = cube_grid().cast_to_unstructured_grid()
    with pytest.raises(DataError) as err:
        filters.volume_grid(mesh, p(kind="volume", variable="point:f"), 1000)
    assert err.value.code == "analysis_needs_image"


def test_dataset_payload_mesh_and_empty():
    grid = cube_grid()
    result, method = filters.contour(grid, p(kind="contour", variable="point:f", values=[0.0]))
    arrays, manifest = convert.dataset_payload(result, "a" * 64, method, 100_000)
    assert manifest["kind"] == "mesh"
    assert arrays["triangles"].max() < manifest["point_count"]
    assert "point:isovalue" in [v["key"] for v in manifest["variables"]]
    _, empty = convert.dataset_payload(pv.PolyData(), "a" * 64, method, 100_000)
    assert empty["kind"] == "empty"


def test_dataset_payload_too_large():
    grid = cube_grid()
    result, method = filters.slice_plane(grid, p(kind="slice", origin=[0, 0, 0], normal=[1, 0, 0]))
    with pytest.raises(DataError) as err:
        convert.dataset_payload(result, "a" * 64, method, 3)
    assert err.value.code == "analysis_too_large"


def test_segments_from_polylines():
    line = pv.PolyData(np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [0, 1, 0], [0, 2, 0]], dtype=float), lines=[3, 0, 1, 2, 2, 3, 4])
    assert convert._segments(line).tolist() == [[0, 1], [1, 2], [3, 4]]


def test_lines_payload():
    line = pv.PolyData(np.array([[0, 0, 0], [1, 0, 0]], dtype=float), lines=[2, 0, 1])
    line.point_data["speed"] = [1.0, 2.0]
    arrays, manifest = convert.dataset_payload(line, "a" * 64, {}, 100)
    assert manifest["kind"] == "lines"
    assert manifest["segment_count"] == 1
    assert [v["key"] for v in manifest["variables"]] == ["point:speed"]
