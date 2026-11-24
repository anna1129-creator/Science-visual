import numpy as np
import pytest
import pytest_asyncio
import pyvista as pv
from helpers import floats, make_project, ready, vtk_bytes
from pydantic import TypeAdapter, ValidationError

from app.analysis import expressions, filters
from app.analysis.params import AnalysisParams, ProcessingStep
from app.datasets.issues import DataError

STEP = TypeAdapter(ProcessingStep)
PARAMS = TypeAdapter(AnalysisParams)


def grid(n: int = 5) -> pv.ImageData:
    """[-1,1]^3: f = x, U = (x, 0, 0), id = 셀 번호."""
    image = pv.ImageData(dimensions=(n, n, n), spacing=(2 / (n - 1),) * 3, origin=(-1, -1, -1))
    points = np.asarray(image.points)
    image.point_data["f"] = points[:, 0].copy()
    image.point_data["U"] = np.column_stack([points[:, 0], np.zeros(len(points)), np.zeros(len(points))])
    image.cell_data["id"] = np.arange(image.n_cells, dtype=float)
    return image


# ---------- 식 검사 ----------

@pytest.mark.parametrize(
    "expression, used",
    [
        ("f * 2 + 1", {"f"}),
        ("sqrt(f**2)", {"f"}),
        ("mag(U)", {"U"}),
        ("U[0] - x", {"U", "x"}),
        ("max(f, 0) + min(f, 1)", {"f"}),
        ("pi * e", set()),
        ("-f", {"f"}),
    ],
)
def test_check_accepts(expression, used):
    assert expressions.check(expression, {"f"}, {"U"}, coordinates=True) == used


@pytest.mark.parametrize(
    "expression, code",
    [
        ("f +", "calculator_syntax"),
        ("g * 2", "calculator_unknown_name"),
        ("U * 2", "calculator_vector"),
        ("__import__('os')", "calculator_unknown_name"),
        ("f.real", "calculator_not_allowed"),
        ("f if f else 1", "calculator_not_allowed"),
        ("'text'", "calculator_not_allowed"),
        ("U[3]", "calculator_not_allowed"),
        ("f[0]", "calculator_not_allowed"),
        ("sqrt(f, f)", "calculator_not_allowed"),
        ("mag(U, U)", "calculator_not_allowed"),
        ("[f]", "calculator_not_allowed"),
        ("f == 1", "calculator_not_allowed"),
        ("sqrt(x=f)", "calculator_not_allowed"),
        ("True + f", "calculator_not_allowed"),
    ],
)
def test_check_rejects(expression, code):
    with pytest.raises(DataError) as err:
        expressions.check(expression, {"f"}, {"U"}, coordinates=True)
    assert err.value.code == code


def test_coordinates_only_for_points():
    with pytest.raises(DataError):
        expressions.check("x + 1", set(), set(), coordinates=False)


def test_too_long_expression():
    with pytest.raises(DataError) as err:
        expressions.check("+".join(["f"] * 150), {"f"}, set(), True)
    assert err.value.code == "calculator_too_long"


def test_evaluate_values():
    arrays = {"f": np.array([1.0, 4.0]), "U": np.array([[3.0, 4.0, 0.0], [0.0, 0.0, 2.0]])}
    assert expressions.evaluate("sqrt(f) + mag(U)", arrays, 2).tolist() == [6.0, 4.0]
    assert expressions.evaluate("2", arrays, 2).tolist() == [2.0, 2.0]


def test_evaluate_division_by_zero_is_not_hidden():
    values = expressions.evaluate("1 / f", {"f": np.array([0.0, 2.0])}, 2)
    assert np.isinf(values[0])
    assert values[1] == 0.5


# ---------- 처리 단계 ----------

def test_calculator_step_adds_variable():
    result, method = filters.calculator(grid(), STEP.validate_python({"op": "calculator", "name": "g", "expression": "f * 2 + x"}))
    assert np.allclose(np.asarray(result.point_data["g"]), 3 * np.asarray(result.points)[:, 0])
    assert method["output"] == "point:g"
    assert method["nonfinite"] == 0


def test_calculator_cell_values():
    result, _ = filters.calculator(grid(), STEP.validate_python({"op": "calculator", "name": "half", "association": "cell", "expression": "id / 2"}))
    assert np.array_equal(np.asarray(result.cell_data["half"]), np.arange(result.n_cells) / 2)


def test_calculator_leaves_original_untouched():
    original = grid()
    filters.calculator(original, STEP.validate_python({"op": "calculator", "name": "g", "expression": "f"}))
    assert "g" not in original.point_data.keys()


def test_resample_marks_outside_points_nan():
    sphere = pv.Sphere(radius=1.0)
    volume = sphere.delaunay_3d()
    volume.point_data["r"] = np.linalg.norm(np.asarray(volume.points), axis=1)
    result, method = filters.resample(volume, STEP.validate_python({"op": "resample", "dimensions": [8, 8, 8]}))
    assert isinstance(result, pv.ImageData)
    assert tuple(result.dimensions) == (8, 8, 8)
    values = np.asarray(result.point_data["r"])
    assert np.isnan(values).sum() == method["outside_points"] > 0
    assert "vtkValidPointMask" not in result.point_data.keys()
    assert "interpolated" in method["values"]


def test_resample_inside_values_match_linear_field():
    result, _ = filters.resample(grid(), STEP.validate_python({"op": "resample", "dimensions": [9, 9, 9]}))
    values = np.asarray(result.point_data["f"])
    finite = np.isfinite(values)
    assert np.allclose(values[finite], np.asarray(result.points)[finite, 0], atol=1e-6)


def test_cell_to_point_averages():
    result, method = filters.cell_to_point(grid(3), STEP.validate_python({"op": "cell_to_point"}))
    assert "id" in result.point_data.keys()
    assert "id" in result.cell_data.keys()
    assert method["values"].startswith("averaged")


def test_apply_pipeline_records_each_step():
    params = PARAMS.validate_python(
        {
            "kind": "surface",
            "pipeline": [
                {"op": "calculator", "name": "g", "expression": "f + 1"},
                {"op": "threshold", "variable": "point:g", "lower": 1.5, "upper": 2},
            ],
        }
    )
    mesh, methods = filters.apply_pipeline(grid(), params.pipeline)
    assert [m["step"] for m in methods] == ["calculator", "threshold"]
    assert np.asarray(mesh.point_data["g"]).min() >= 1.5


def test_pipeline_empty_result_fails_clearly():
    pipeline = PARAMS.validate_python(
        {"kind": "surface", "pipeline": [{"op": "threshold", "variable": "point:f", "lower": 5, "upper": 6}]}
    ).pipeline
    with pytest.raises(DataError) as err:
        filters.apply_pipeline(grid(), pipeline)
    assert err.value.code == "pipeline_empty"


@pytest.mark.parametrize(
    "step",
    [
        {"op": "resample", "dimensions": [1, 8, 8]},
        {"op": "resample", "dimensions": [8, 8]},
        {"op": "calculator", "name": "1bad", "expression": "f"},
        {"op": "calculator", "name": "g", "expression": ""},
        {"op": "threshold", "variable": "point:f", "lower": 2, "upper": 1},
        {"op": "unknown"},
    ],
)
def test_step_validation(step):
    with pytest.raises(ValidationError):
        STEP.validate_python(step)


def test_pipeline_length_limit():
    with pytest.raises(ValidationError):
        PARAMS.validate_python({"kind": "surface", "pipeline": [{"op": "cell_to_point"}] * 11})


# ---------- API ----------

@pytest_asyncio.fixture
async def data(client, app, tmp_path):
    """VTU(비정형) 데이터."""
    project = await make_project(client)
    mesh = grid().cast_to_unstructured_grid()
    dataset = await ready(client, app, project["id"], "g.vtu", vtk_bytes(mesh, "vtu", tmp_path))
    return dataset


async def analyze(client, app, dataset_id, params):
    """계산 요청 → 끝까지."""
    res = await client.post(f"/datasets/{dataset_id}/analyses", json={"params": params})
    assert res.status_code in (200, 202), res.text
    await app.state.runner.drain()
    return (await client.get(f"/analyses/{res.json()['derivation']['id']}")).json()


@pytest.mark.asyncio
async def test_resample_enables_volume_for_unstructured(client, app, data):
    params = {"kind": "volume", "variable": "point:f", "pipeline": [{"op": "resample", "dimensions": [6, 6, 6]}]}
    d = await analyze(client, app, data["id"], params)
    assert d["status"] == "ready", d
    assert d["display"]["volume"]["dimensions"] == [6, 6, 6]
    assert d["display"]["method"]["pipeline"][0]["filter"] == "vtkResampleToImage"


@pytest.mark.asyncio
async def test_volume_without_resample_still_rejected(client, data):
    res = await client.post(f"/datasets/{data['id']}/analyses", json={"params": {"kind": "volume", "variable": "point:f"}})
    assert res.json()["detail"]["code"] == "analysis_needs_image"


@pytest.mark.asyncio
async def test_calculator_then_contour(client, app, data):
    params = {
        "kind": "contour", "variable": "point:g", "values": [0.5],
        "pipeline": [{"op": "calculator", "name": "g", "expression": "f + 0.5"}],
    }
    d = await analyze(client, app, data["id"], params)
    points = floats((await client.get(f"/analyses/{d['id']}/display/positions")).content).reshape(-1, 3)
    assert np.allclose(points[:, 0] + d["display"]["origin"][0], 0, atol=1e-6)


@pytest.mark.asyncio
async def test_surface_after_threshold(client, app, data):
    params = {"kind": "surface", "pipeline": [{"op": "threshold", "variable": "cell:id", "lower": 0, "upper": 7}]}
    d = await analyze(client, app, data["id"], params)
    assert d["display"]["kind"] == "mesh"


@pytest.mark.asyncio
async def test_cell_to_point_enables_contour_of_cell_data(client, app, data):
    params = {"kind": "contour", "variable": "point:id", "values": [10], "pipeline": [{"op": "cell_to_point"}]}
    d = await analyze(client, app, data["id"], params)
    assert d["status"] == "ready"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "params, code",
    [
        ({"kind": "surface", "pipeline": [{"op": "calculator", "name": "g", "expression": "nope + 1"}]}, "calculator_unknown_name"),
        ({"kind": "surface", "pipeline": [{"op": "calculator", "name": "f", "expression": "x"}]}, "calculator_name_taken"),
        ({"kind": "surface", "pipeline": [{"op": "calculator", "name": "g", "expression": "U * 2"}]}, "calculator_vector"),
        ({"kind": "contour", "variable": "point:g", "values": [1]}, "unknown_variable"),
        ({"kind": "contour", "variable": "cell:id", "values": [1]}, "analysis_needs_point_data"),
    ],
)
async def test_pipeline_checked_before_running(client, data, params, code):
    res = await client.post(f"/datasets/{data['id']}/analyses", json={"params": params})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == code


@pytest.mark.asyncio
async def test_pipeline_changes_cache_key(client, app, data):
    plain = await analyze(client, app, data["id"], {"kind": "surface"})
    piped = await analyze(client, app, data["id"], {"kind": "surface", "pipeline": [{"op": "cell_to_point"}]})
    assert plain["id"] != piped["id"]
