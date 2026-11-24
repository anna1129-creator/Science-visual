import math

import numpy as np
import pytest

from app.datasets import csv_reader as reader
from app.datasets.issues import DataError, Issues


def parse(text: str, delimiter: str = ",") -> tuple[reader.ParsedCsv, Issues]:
    """글 → 열과 문제 목록."""
    issues = Issues()
    return reader.parse(text, delimiter, issues), issues


def codes(issues: Issues) -> list[str]:
    """문제 코드만."""
    return [i["code"] for i in issues.items]


def test_decode_utf8_bom():
    text, encoding = reader.decode("﻿x,y\n1,2\n".encode("utf-8"))
    assert text.startswith("x,y")
    assert encoding == "utf-8-sig"


def test_decode_cp949_from_excel():
    text, encoding = reader.decode("온도,압력\n1,2\n".encode("cp949"))
    assert encoding == "cp949"
    assert text.startswith("온도")


def test_decode_unknown_encoding_fails():
    with pytest.raises(DataError) as err:
        reader.decode(b"\xff\xfe\xfa\xfb\x80\x81")
    assert err.value.code == "csv_encoding"


def test_decode_head_drops_cut_character():
    raw = "가나".encode("utf-8")[:-1]
    assert reader.decode_head(raw, "utf-8-sig") == "가"


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_sniff_delimiter(delimiter):
    text = delimiter.join(["x", "y", "z"]) + "\n" + delimiter.join(["1", "2", "3"]) + "\n"
    assert reader.sniff_delimiter(text) == delimiter


def test_sniff_falls_back_to_comma():
    assert reader.sniff_delimiter("single\n1\n2\n") == ","


@pytest.mark.parametrize(
    "cell, kind",
    [("1.5", "number"), (" -2e3 ", "number"), ("", "empty"), ("   ", "empty"), ("nan", "nan"), ("NaN", "nan"),
     ("inf", "inf"), ("-Infinity", "inf"), ("abc", "text"), ("1_000", "text"), ("1,5", "text")],
)
def test_parse_number(cell, kind):
    assert reader.parse_number(cell)[0] == kind


def test_parse_number_keeps_value():
    assert reader.parse_number("3.25")[1] == 3.25
    assert math.isnan(reader.parse_number("")[1])


def test_parse_basic_columns():
    parsed, issues = parse("x,y,z,p\n0,0,0,1.5\n1,0,0,2.5\n")
    assert [c.name for c in parsed.columns] == ["x", "y", "z", "p"]
    assert parsed.row_count == 2
    assert np.array_equal(parsed.columns[3].values, [1.5, 2.5])
    assert issues.items == []


def test_parse_skips_blank_lines():
    parsed, _ = parse("\n\nx,y\n1,2\n\n3,4\n")
    assert parsed.row_count == 2
    assert parsed.blank_rows == 1


def test_parse_header_units_split():
    parsed, _ = parse("x [m],pressure (Pa)\n1,2\n")
    assert [(c.name, c.unit, c.header) for c in parsed.columns] == [
        ("x", "m", "x [m]"),
        ("pressure", "Pa", "pressure (Pa)"),
    ]


def test_parse_ragged_rows_are_excluded_and_reported():
    parsed, issues = parse("x,y\n1,2\n3\n5,6\n7,8\n")
    assert parsed.row_count == 3
    assert parsed.ragged_count == 1
    assert parsed.ragged_lines == [3]
    assert codes(issues) == ["csv_ragged_rows"]


def test_parse_trailing_delimiter_is_not_ragged():
    parsed, issues = parse("x,y\n1,2,\n3,4,\n")
    assert parsed.row_count == 2
    assert issues.items == []


def test_parse_mostly_ragged_fails():
    with pytest.raises(DataError) as err:
        parse("x,y,z\n1\n2\n3,4,5\n")
    assert err.value.code == "csv_inconsistent_rows"


def test_parse_duplicate_columns_fail():
    with pytest.raises(DataError) as err:
        parse("x,x [m],y\n1,2,3\n")
    assert err.value.code == "csv_duplicate_columns"
    assert err.value.params["names"] == ["x"]


def test_parse_unnamed_column_with_values():
    parsed, issues = parse("x,,y\n1,5,2\n")
    assert [c.name for c in parsed.columns] == ["x", "column_2", "y"]
    assert "csv_unnamed_column" in codes(issues)


def test_parse_drops_empty_unnamed_column():
    parsed, issues = parse("x,y,\n1,2,\n3,4,\n")
    assert [c.name for c in parsed.columns] == ["x", "y"]
    assert codes(issues) == ["csv_empty_column_dropped"]
    assert issues.items[0]["level"] == "info"


def test_parse_unnamed_trailing_column_without_values_dropped():
    parsed, issues = parse("x,,y\n1,,2\n")
    assert [c.name for c in parsed.columns] == ["x", "y"]
    assert codes(issues) == ["csv_empty_column_dropped"]


def test_parse_text_values_warned_and_not_numeric():
    parsed, issues = parse("x,label\n1,a\n2,b\n")
    label = parsed.columns[1]
    assert not label.numeric
    assert label.text_count == 2
    assert label.first_text_row == 1
    assert codes(issues) == ["csv_text_values"]


def test_parse_empty_column_warned():
    parsed, issues = parse("x,y\n1,\n2,\n")
    assert not parsed.columns[1].numeric
    assert codes(issues) == ["csv_empty_column"]


def test_parse_counts_empty_nan_inf():
    parsed, _ = parse("v\n1\n\nnan\ninf\n")
    col = parsed.columns[0]
    assert (col.empty_count, col.nan_count, col.inf_count) == (0, 1, 1)


def test_parse_empty_cells_inside_rows():
    parsed, _ = parse("x,v\n1,\n2,3\n")
    col = parsed.columns[1]
    assert col.empty_count == 1
    assert col.numeric


def test_parse_empty_file_fails():
    with pytest.raises(DataError) as err:
        parse("\n\n")
    assert err.value.code == "csv_empty"


def test_parse_header_only_fails():
    with pytest.raises(DataError) as err:
        parse("x,y\n")
    assert err.value.code == "csv_no_rows"


def test_parse_quoted_cells():
    parsed, _ = parse('name,x\n"a, b",1\n')
    assert parsed.columns[0].text_count == 1
    assert parsed.columns[1].values[0] == 1


@pytest.mark.parametrize(
    "header, expected",
    [
        ("x,y,z,p", {"x": "x", "y": "y", "z": "z"}),
        ("X,Y,Z", {"x": "X", "y": "Y", "z": "Z"}),
        ("x [m],y [m],z [m]", {"x": "x", "y": "y", "z": "z"}),
        ("Points:0,Points:1,Points:2,U", {"x": "Points:0", "y": "Points:1", "z": "Points:2"}),
        ("coordinates:0,coordinates:1", {"x": "coordinates:0", "y": "coordinates:1", "z": None}),
        ("x,y,t", {"x": "x", "y": "y", "z": None}),
        ("a,b,c", {"x": None, "y": None, "z": None}),
    ],
)
def test_detect_coordinates(header, expected):
    width = header.count(",") + 1
    parsed, _ = parse(header + "\n" + ",".join(["1"] * width) + "\n")
    assert reader.detect_coordinates(parsed.columns) == expected


def test_detect_coordinates_ignores_text_columns():
    parsed, _ = parse("x,y\na,1\n")
    assert reader.detect_coordinates(parsed.columns)["x"] is None


def test_check_mapping_ok():
    parsed, _ = parse("a,b,c\n1,2,3\n")
    assert reader.check_mapping(parsed.columns, {"x": "a", "y": "b", "z": None}) == {
        "x": "a", "y": "b", "z": None, "time": None,
    }


def test_check_mapping_with_time():
    parsed, _ = parse("a,b,c\n1,2,3\n")
    assert reader.check_mapping(parsed.columns, {"x": "a", "y": "b", "time": "c"})["time"] == "c"


def test_check_mapping_time_cannot_be_coordinate():
    parsed, _ = parse("a,b,c\n1,2,3\n")
    with pytest.raises(DataError) as err:
        reader.check_mapping(parsed.columns, {"x": "a", "y": "b", "time": "a"})
    assert err.value.code == "mapping_duplicate"


@pytest.mark.parametrize(
    "mapping, code",
    [
        ({"x": "a", "y": None}, "mapping_axis_required"),
        ({"x": "a", "y": "nope"}, "mapping_column_invalid"),
        ({"x": "a", "y": "label"}, "mapping_column_invalid"),
        ({"x": "a", "y": "a"}, "mapping_duplicate"),
    ],
)
def test_check_mapping_errors(mapping, code):
    parsed, _ = parse("a,b,label\n1,2,q\n")
    with pytest.raises(DataError) as err:
        reader.check_mapping(parsed.columns, mapping)
    assert err.value.code == code


@pytest.mark.parametrize("name", ["time", "Time", "TIME", "t", "timestep", "time_step"])
def test_detect_time(name):
    parsed, _ = parse(f"x,y,{name}\n1,2,0\n")
    coords = reader.detect_coordinates(parsed.columns)
    assert reader.detect_time(parsed.columns, coords).name == name


@pytest.mark.parametrize("name", ["T", "temp", "times", "dt"])
def test_detect_time_rejects_lookalikes(name):
    parsed, _ = parse(f"x,y,{name}\n1,2,300\n")
    coords = reader.detect_coordinates(parsed.columns)
    assert reader.detect_time(parsed.columns, coords) is None


def test_detect_time_skips_coordinate_column():
    parsed, _ = parse("t,y\n1,2\n")
    assert reader.detect_time(parsed.columns, {"x": "t", "y": "y", "z": None}) is None


def test_detect_time_none():
    parsed, _ = parse("x,y\n1,2\n")
    assert reader.detect_time(parsed.columns, {"x": "x", "y": "y", "z": None}) is None
