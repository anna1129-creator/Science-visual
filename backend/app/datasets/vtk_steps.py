from __future__ import annotations

import numpy as np

from app.lazy import lazy
from app.datasets import display
from app.datasets import vtk_reader as reader
from app.datasets.issues import DataError
from app.datasets.stats import array_stats, bounds_of, is_degenerate
from app.datasets.units import unit_issues

pv = lazy("pyvista")


def step_file(state: dict) -> None:
    """1 파일: 비었는지 · 머리 모양."""
    if state["path"].stat().st_size == 0:
        raise DataError("file_empty")
    reader.check_header(state["path"], state["ext"])


def step_structure(state: dict) -> None:
    """2 구조: 읽기 · 점 · 셀 · 범위."""
    issues = state["issues"]
    mesh, warnings = reader.read_mesh(state["path"], state["ext"])
    for message in warnings:
        issues.warning("vtk_reader_warning", message=message)
    if mesh.n_points == 0:
        raise DataError("vtk_no_points")
    points = np.asarray(mesh.points)
    bad = int((~np.isfinite(points).all(axis=1)).sum())
    if bad:
        issues.warning("vtk_nonfinite_points", count=bad)
    bounds = bounds_of(points)
    if is_degenerate(bounds):
        issues.warning("bounds_degenerate")
    state["mesh"] = mesh
    meta = {
        "kind": "mesh",
        "vtk_type": type(mesh).__name__,
        "n_points": int(mesh.n_points),
        "n_cells": int(mesh.n_cells),
        "bounds": bounds,
        "cell_types": reader.cell_types(mesh),
        "coordinates": {"system": "cartesian", "columns": None, "source": "file", "planar": False},
    }
    if isinstance(mesh, pv.ImageData):
        meta["image"] = {
            "dimensions": [int(v) for v in mesh.dimensions],
            "spacing": [float(v) for v in mesh.spacing],
            "origin": [float(v) for v in mesh.origin],
        }
    state["meta"] = meta


def step_variables(state: dict) -> None:
    """3 변수: 점 · 셀 배열 통계."""
    issues = state["issues"]
    mesh = state["mesh"]
    variables = []
    for association, data in (("point", mesh.point_data), ("cell", mesh.cell_data)):
        for name in data.keys():
            stats = array_stats(np.asarray(data[name]))
            if stats is None:
                issues.info("vtk_non_numeric_array", name=name, association=association)
                continue
            key = f"{association}:{name}"
            if stats["nan_count"]:
                issues.warning("values_nan", key=key, count=stats["nan_count"])
            if stats["inf_count"]:
                issues.warning("values_infinite", key=key, count=stats["inf_count"])
            variables.append(
                {"key": key, "name": name, "association": association, "unit": None, "unit_source": None, **stats}
            )
    if not variables:
        issues.info("no_variables")
    state["meta"]["variables"] = variables


def step_units(state: dict) -> None:
    """4 단위 · 좌표계: VTK 에는 단위 칸이 없어 사용자가 정해야 한다."""
    coords = state["meta"]["coordinates"]
    coords["length_unit"] = None
    coords["length_unit_source"] = None
    coords["units_differ"] = None
    for issue in unit_issues(state["meta"]):
        state["issues"].add(issue["level"], issue["code"], **issue["params"])


def step_time(state: dict) -> None:
    """5 시간축: 파일 하나는 한 시각."""
    found = reader.time_value(state["mesh"])
    if found is None:
        state["meta"]["time"] = None
        return
    name, value = found
    state["meta"]["time"] = {"source": f"field:{name}", "column": None, "distinct": 1, "min": value, "max": value}
    state["issues"].info("time_single_step", value=value)


def step_preview(state: dict) -> None:
    """6 미리보기: 겉면 삼각형, 면이 없으면 점."""
    mesh = state["mesh"]
    shell = reader.surface(mesh)
    if reader.has_faces(shell):
        _mesh_display(state, mesh, shell)
    else:
        _points_display(state, mesh)


def _mesh_display(state: dict, mesh: pv.DataSet, shell: pv.PolyData) -> None:
    """삼각형 표시 파일."""
    issues = state["issues"]
    sha = state["sha256"]
    path = state["display_path"]
    if not isinstance(mesh, pv.PolyData):
        issues.info("display_outer_surface", vtk_type=type(mesh).__name__)
    tri = reader.triangles(shell)
    count = int(tri.n_cells)
    limit = state["limits"]["triangles"]
    if count > limit:
        issues.warning("display_too_large", triangles=count, limit=limit)
        display.clear(path)
        state["display"] = display.manifest(
            "bbox", sha, bounds=state["meta"]["bounds"], triangle_count=count, reason="too_large"
        )
        return
    faces = np.asarray(tri.faces).reshape(-1, 4)
    if not (faces[:, 0] == 3).all():
        raise DataError("display_triangulation_failed")
    points = np.asarray(tri.points, dtype=np.float64)
    origin = display.origin_of(points)
    arrays = {"positions": display.positions(points, origin), "triangles": faces[:, 1:].astype(np.uint32)}
    variables = []
    for index, variable in enumerate(state["meta"]["variables"]):
        data = tri.point_data if variable["association"] == "point" else tri.cell_data
        if variable["name"] in data.keys():
            arrays[f"v{index}"] = display.as_display(data[variable["name"]])
            variables.append(display.display_variable(variable, index))
    display.save(path, arrays)
    state["display"] = display.manifest(
        "mesh",
        sha,
        point_count=int(tri.n_points),
        points_total=int(tri.n_points),
        triangle_count=count,
        bounds=bounds_of(points),
        origin=origin,
        variables=variables,
        method=display.MESH_METHOD,
    )


def _points_display(state: dict, mesh: pv.DataSet) -> None:
    """점 표시 파일. 셀 값은 점에 옮기지 않는다(보간이 되므로)."""
    issues = state["issues"]
    sha = state["sha256"]
    if isinstance(mesh, pv.PolyData) and mesh.GetNumberOfLines():
        issues.info("display_lines_as_points")
    points = np.asarray(mesh.points, dtype=np.float64)
    finite = np.isfinite(points).all(axis=1)
    rows = np.nonzero(finite)[0]
    total = int(rows.size)
    stride = display.stride_for(total, state["limits"]["points"])
    rows = rows[::stride]
    if stride > 1:
        issues.info("display_sampled", stride=stride, shown=int(rows.size), total=total)
    shown = points[rows]
    origin = display.origin_of(shown)
    arrays = {"positions": display.positions(shown, origin)}
    variables = []
    hidden = 0
    for index, variable in enumerate(state["meta"]["variables"]):
        if variable["association"] != "point":
            hidden += 1
            continue
        arrays[f"v{index}"] = display.as_display(np.asarray(mesh.point_data[variable["name"]])[rows])
        variables.append(display.display_variable(variable, index))
    if hidden:
        issues.info("display_cell_values_hidden", count=hidden)
    display.save(state["display_path"], arrays)
    state["display"] = display.manifest(
        "points",
        sha,
        point_count=int(rows.size),
        points_total=total,
        stride=stride,
        skipped=int((~finite).sum()),
        bounds=bounds_of(shown),
        origin=origin,
        variables=variables,
        method=display.POINTS_METHOD,
    )
