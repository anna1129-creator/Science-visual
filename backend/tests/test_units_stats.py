import math

import numpy as np
import pytest

from app.datasets.stats import array_stats, bounds_of, is_degenerate
from app.datasets.units import coordinate_unit, refresh_report, split_header, unit_issues


@pytest.mark.parametrize(
    "header, expected",
    [
        ("pressure [Pa]", ("pressure", "Pa")),
        ("U (m/s)", ("U", "m/s")),
        ("T[K]", ("T", "K")),
        ("  density  [kg/m^3] ", ("density", "kg/m^3")),
        ("plain", ("plain", None)),
        ("[m]", ("[m]", None)),
        ("f(x)", ("f", "x")),
        ("a [b] c", ("a [b] c", None)),
    ],
)
def test_split_header(header, expected):
    assert split_header(header) == expected


def test_coordinate_unit_same():
    assert coordinate_unit(["m", "m", "m"]) == ("m", None)


def test_coordinate_unit_differs():
    assert coordinate_unit(["m", "mm", "m"]) == (None, ["m", "mm"])


def test_coordinate_unit_partly_missing_is_not_guessed():
    assert coordinate_unit(["m", None, "m"]) == (None, None)


def test_coordinate_unit_none():
    assert coordinate_unit([None, None]) == (None, None)


def meta(units, length_unit=None, differ=None):
    """단위 검사용 메타."""
    return {
        "variables": [{"key": f"point:v{i}", "unit": u} for i, u in enumerate(units)],
        "coordinates": {"length_unit": length_unit, "units_differ": differ},
    }


def test_unit_issues_all_known():
    assert unit_issues(meta(["Pa"], "m")) == []


def test_unit_issues_missing():
    issues = unit_issues(meta(["Pa", None, None]))
    assert [i["code"] for i in issues] == ["units_missing", "length_unit_missing"]
    assert issues[0]["params"] == {"count": 2, "keys": ["point:v1", "point:v2"]}


def test_unit_issues_coordinate_units_differ():
    issues = unit_issues(meta([], differ=["m", "mm"]))
    assert [i["code"] for i in issues] == ["coordinate_units_differ"]


def test_unit_issues_lists_at_most_ten_keys():
    issues = unit_issues(meta([None] * 15, "m"))
    assert issues[0]["params"]["count"] == 15
    assert len(issues[0]["params"]["keys"]) == 10


def test_refresh_report_keeps_other_issues():
    report = {
        "steps": {"units": "warning", "file": "ok"},
        "issues": [
            {"level": "warning", "code": "csv_ragged_rows", "params": {}},
            {"level": "warning", "code": "units_missing", "params": {}},
        ],
    }
    fresh = refresh_report(report, meta(["Pa"], "m"))
    assert [i["code"] for i in fresh["issues"]] == ["csv_ragged_rows"]
    assert fresh["steps"]["units"] == "ok"
    assert report["steps"]["units"] == "warning"


def test_refresh_report_from_none():
    fresh = refresh_report(None, meta([None], "m"))
    assert [i["code"] for i in fresh["issues"]] == ["units_missing"]


def test_array_stats_scalar():
    stats = array_stats(np.array([3.0, -1.0, 2.0]))
    assert stats["components"] == 1
    assert stats["min"] == [-1.0]
    assert stats["max"] == [3.0]
    assert stats["count"] == 3
    assert "magnitude" not in stats


def test_array_stats_ignores_nan_and_inf_for_limits():
    stats = array_stats(np.array([1.0, np.nan, np.inf, -2.0]))
    assert stats["min"] == [-2.0]
    assert stats["max"] == [1.0]
    assert stats["nan_count"] == 1
    assert stats["inf_count"] == 1


def test_array_stats_all_nan():
    stats = array_stats(np.array([np.nan, np.nan]))
    assert stats["min"] == [None]
    assert stats["max"] == [None]


def test_array_stats_vector_and_magnitude():
    stats = array_stats(np.array([[3.0, 4.0, 0.0], [0.0, 0.0, 1.0]]))
    assert stats["components"] == 3
    assert stats["min"] == [0.0, 0.0, 0.0]
    assert stats["max"] == [3.0, 4.0, 1.0]
    assert stats["magnitude"] == {"min": 1.0, "max": 5.0}


def test_array_stats_magnitude_skips_rows_with_nan():
    stats = array_stats(np.array([[3.0, 4.0], [np.nan, 100.0]]))
    assert stats["magnitude"] == {"min": 5.0, "max": 5.0}


def test_array_stats_keeps_float64_precision():
    stats = array_stats(np.array([1.0000000001, 1.0], dtype=np.float64))
    assert stats["max"] == [1.0000000001]


def test_array_stats_integer_dtype():
    stats = array_stats(np.array([1, 2, 3], dtype=np.int32))
    assert stats["dtype"] == "int32"
    assert stats["max"] == [3.0]


def test_array_stats_non_numeric():
    assert array_stats(np.array(["a", "b"])) is None


def test_bounds_of_skips_nonfinite():
    points = np.array([[0, 0, 0], [1, 2, 3], [np.nan, 9, 9]])
    assert bounds_of(points) == [0.0, 1.0, 0.0, 2.0, 0.0, 3.0]


def test_bounds_of_empty():
    assert bounds_of(np.empty((0, 3))) is None


def test_is_degenerate():
    assert is_degenerate([1, 1, 2, 2, 3, 3])
    assert not is_degenerate([0, 1, 0, 0, 0, 0])
    assert not is_degenerate(None)


def test_magnitude_matches_definition():
    vector = np.array([[1.0, 2.0, 2.0]])
    assert array_stats(vector)["magnitude"]["max"] == pytest.approx(math.sqrt(9))
