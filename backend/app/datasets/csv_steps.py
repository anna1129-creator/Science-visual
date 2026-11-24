import numpy as np

from app.datasets import csv_reader as reader
from app.datasets import display
from app.datasets.issues import DataError
from app.datasets.stats import array_stats, bounds_of
from app.datasets.units import coordinate_unit, unit_issues

MAX_TIME_STEPS = 10_000


def _columns(state: dict) -> dict:
    """이름 → 열."""
    return {c.name: c for c in state["parsed"].columns}


def step_file(state: dict) -> None:
    """1 파일: 글자 풀기와 구분자."""
    raw = state["path"].read_bytes()
    if not raw.strip():
        raise DataError("file_empty")
    text, encoding = reader.decode(raw)
    if encoding != "utf-8-sig":
        state["issues"].info("csv_encoding_detected", encoding=encoding)
    state["text"] = text
    state["encoding"] = encoding
    state["delimiter"] = reader.sniff_delimiter(text)


def step_structure(state: dict) -> None:
    """2 구조: 열 · 줄 · 좌표 열."""
    issues = state["issues"]
    parsed = reader.parse(state.pop("text"), state["delimiter"], issues)
    state["parsed"] = parsed
    mapping = state.get("mapping")
    if mapping:
        chosen = reader.check_mapping(parsed.columns, mapping)
        coords = {axis: chosen[axis] for axis in ("x", "y", "z")}
        state["time_choice"] = chosen["time"]
    else:
        coords = reader.detect_coordinates(parsed.columns)
    if coords["x"] is None:
        issues.warning("csv_no_coordinates")
    elif coords["z"] is None:
        issues.info("csv_planar", x=coords["x"], y=coords["y"])
    by_name = _columns(state)
    bounds = None
    finite_points = 0
    if coords["x"] is not None:
        points = _points(by_name, coords)
        finite_points = int(np.isfinite(points).all(axis=1).sum())
        bounds = bounds_of(points)
    state["meta"] = {
        "kind": "table",
        "encoding": state["encoding"],
        "delimiter": state["delimiter"],
        "row_count": parsed.row_count,
        "blank_rows": parsed.blank_rows,
        "n_points": finite_points,
        "bounds": bounds,
        "columns": [
            {
                "name": c.name,
                "header": c.header,
                "unit": c.unit,
                "numeric": c.numeric,
                "empty_count": c.empty_count,
                "text_count": c.text_count,
            }
            for c in parsed.columns
        ],
        "coordinates": {
            "system": "cartesian",
            "columns": coords,
            "source": "user" if mapping else "detected",
            "planar": coords["x"] is not None and coords["z"] is None,
        },
    }


def _points(by_name: dict, coords: dict) -> np.ndarray:
    """좌표 열 → (n, 3). z 가 없으면 0 평면."""
    x = by_name[coords["x"]].values
    y = by_name[coords["y"]].values
    z = by_name[coords["z"]].values if coords["z"] else np.zeros_like(x)
    return np.column_stack([x, y, z])


def step_variables(state: dict) -> None:
    """3 변수: 숫자 열 통계."""
    issues = state["issues"]
    variables = []
    for col in state["parsed"].columns:
        if not col.numeric:
            continue
        stats = array_stats(col.values)
        if col.inf_count:
            issues.warning("values_infinite", key=f"point:{col.name}", count=col.inf_count)
        variables.append(
            {
                "key": f"point:{col.name}",
                "name": col.name,
                "association": "point",
                "unit": col.unit,
                "unit_source": "header" if col.unit else None,
                "empty_count": col.empty_count,
                **stats,
            }
        )
    if not variables:
        issues.warning("no_numeric_values")
    state["meta"]["variables"] = variables


def step_units(state: dict) -> None:
    """4 단위 · 좌표계: 머리글의 단위만 쓰고 짐작하지 않는다."""
    meta = state["meta"]
    coords = meta["coordinates"]
    by_name = _columns(state)
    names = [n for n in coords["columns"].values() if n]
    unit, differ = coordinate_unit([by_name[n].unit for n in names]) if names else (None, None)
    coords["length_unit"] = unit
    coords["length_unit_source"] = "header" if unit else None
    coords["units_differ"] = differ
    for issue in unit_issues(meta):
        state["issues"].add(issue["level"], issue["code"], **issue["params"])


def step_time(state: dict) -> None:
    """5 시간축: 시간 열이 있으면 값 개수를 센다. 사용자가 골랐으면 그대로."""
    meta = state["meta"]
    if "time_choice" in state:
        name = state["time_choice"]
        column = _columns(state)[name] if name else None
        chosen_by = "user"
    else:
        column = reader.detect_time(state["parsed"].columns, meta["coordinates"]["columns"])
        chosen_by = "detected"
    state["time_column"] = column
    if column is None:
        meta["time"] = None
        return
    distinct = np.unique(column.values[np.isfinite(column.values)])
    meta["time"] = {
        "source": f"column:{column.name}",
        "chosen_by": chosen_by,
        "column": column.name,
        "distinct": int(distinct.size),
        "min": float(distinct[0]) if distinct.size else None,
        "max": float(distinct[-1]) if distinct.size else None,
    }
    if distinct.size > MAX_TIME_STEPS:
        state["issues"].warning("time_too_many_steps", column=column.name, distinct=int(distinct.size), limit=MAX_TIME_STEPS)
        state["time_column"] = None
    elif distinct.size > 1:
        meta["time"]["values"] = [float(v) for v in distinct]
        state["issues"].info("time_multiple_values", column=column.name, distinct=int(distinct.size))
    elif distinct.size == 1:
        state["issues"].info("time_single_value", column=column.name, value=float(distinct[0]))


def step_ranks(steps: np.ndarray) -> np.ndarray:
    """같은 시각 안에서 몇 번째 행인지(파일 순서)."""
    order = np.argsort(steps, kind="stable")
    sorted_steps = steps[order]
    starts = np.searchsorted(sorted_steps, sorted_steps, side="left")
    ranks = np.empty_like(order)
    ranks[order] = np.arange(steps.size) - starts
    return ranks


def step_preview(state: dict) -> None:
    """6 미리보기: 점 구름 파생. 여러 시각이면 시각마다 따로 고를 수 있게(보간 없음)."""
    issues = state["issues"]
    meta = state["meta"]
    sha = state["sha256"]
    coords = meta["coordinates"]["columns"]
    path = state["display_path"]
    if coords["x"] is None:
        display.clear(path)
        state["display"] = display.manifest("none", sha, reason="no_coordinates")
        return
    by_name = _columns(state)
    points = _points(by_name, coords)
    finite = np.isfinite(points).all(axis=1)
    skipped = int((~finite).sum())
    if skipped:
        issues.warning("display_rows_skipped", count=skipped)
    keep = finite
    column = state.get("time_column")
    times = (meta.get("time") or {}).get("values") if column is not None else None
    if times:
        timed = np.isfinite(column.values)
        if int((keep & ~timed).sum()):
            issues.warning("display_rows_no_time", count=int((keep & ~timed).sum()))
        keep = keep & timed
    rows = np.nonzero(keep)[0]
    total = int(rows.size)
    if total == 0:
        issues.warning("display_no_points")
        display.clear(path)
        state["display"] = display.manifest("none", sha, reason="no_finite_points", skipped=skipped)
        return
    steps = np.searchsorted(np.asarray(times), column.values[rows]).astype(np.uint32) if times else np.zeros(total, np.uint32)
    totals = np.bincount(steps, minlength=len(times) if times else 1)
    stride = display.stride_for(int(totals.max()), state["limits"]["points"])
    chosen = step_ranks(steps) % stride == 0
    rows, steps = rows[chosen], steps[chosen]
    counts = np.bincount(steps, minlength=totals.size)
    if stride > 1:
        issues.info("display_sampled", stride=stride, shown=int(counts.max()), total=int(totals.max()))
    shown_points = points[rows]
    origin = display.origin_of(shown_points)
    arrays = {"positions": display.positions(shown_points, origin)}
    if times:
        arrays["steps"] = steps
    variables = []
    for index, variable in enumerate(meta["variables"]):
        arrays[f"v{index}"] = display.as_display(by_name[variable["name"]].values[rows])
        variables.append(display.display_variable(variable, index))
    display.save(path, arrays)
    time_steps = None
    if times:
        time_steps = {"column": column.name, "values": times, "counts": counts.tolist(), "totals": totals.tolist()}
    state["display"] = display.manifest(
        "points",
        sha,
        point_count=int(counts[0]) if times else int(rows.size),
        points_total=int(totals[0]) if times else total,
        stride=stride,
        skipped=skipped,
        bounds=bounds_of(shown_points),
        origin=origin,
        planar=meta["coordinates"]["planar"],
        time_steps=time_steps,
        variables=variables,
        method=display.POINTS_METHOD,
    )
