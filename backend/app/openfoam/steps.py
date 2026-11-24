"""OpenFOAM 케이스(zip) 검증 6단계. 화면에는 마지막 시각을 보여 주고, 시각마다 파일로 나누기는 따로 한다."""

from app.datasets import vtk_steps
from app.datasets import vtk_reader as vtkr
from app.datasets.issues import DataError
from app.datasets.stats import bounds_of, is_degenerate
from app.datasets.units import unit_issues
from app.openfoam import reader


def _case_dir(state: dict):
    return state["display_path"].parent / "foam_case"


def step_file(state: dict) -> None:
    """1 파일: zip 인지, 안전하게 풀리는지, 케이스가 하나인지."""
    if state["path"].stat().st_size == 0:
        raise DataError("file_empty")
    folder = _case_dir(state)
    reader.safe_extract(state["path"], folder)
    state["case"] = reader.find_case(folder)


def step_structure(state: dict) -> None:
    """2 구조: 시각 목록 · 마지막 시각의 내부 격자."""
    import numpy as np

    case = state["case"]
    r = reader.open_reader(case)
    times = [float(t) for t in r.time_values]
    shown = times[-1] if times else None
    mesh = reader.read_time(r, shown)
    points = np.asarray(mesh.points)
    bounds = bounds_of(points)
    if is_degenerate(bounds):
        state["issues"].warning("bounds_degenerate")
    if any(p.name.startswith("processor") for p in case.iterdir() if p.is_dir()) and not times:
        state["issues"].warning("foam_decomposed_only")
    state["mesh"] = mesh
    state["meta"] = {
        "kind": "mesh",
        "vtk_type": "OpenFOAM",
        "n_points": int(mesh.n_points),
        "n_cells": int(mesh.n_cells),
        "bounds": bounds,
        "cell_types": vtkr.cell_types(mesh),
        "coordinates": {"system": "cartesian", "columns": None, "source": "file", "planar": False},
        "foam": {
            "times": times,
            "shown_time": shown,
            "patches": [p for p in r.patch_array_names if p != "internalMesh"],
            "case": case.name,
        },
    }


def step_variables(state: dict) -> None:
    """3 변수: 셀 값 통계(OpenFOAM 필드는 셀 중심 값)."""
    vtk_steps.step_variables(state)


def step_units(state: dict) -> None:
    """4 단위: 좌표는 m(OpenFOAM 규약), 변수는 필드 파일의 dimensions."""
    meta = state["meta"]
    coords = meta["coordinates"]
    coords["length_unit"] = "m"
    coords["length_unit_source"] = "format"
    coords["units_differ"] = None
    shown = meta["foam"]["shown_time"]
    folder = reader.time_folder(state["case"], shown) if shown is not None else None
    for variable in meta["variables"]:
        unit = reader.field_unit(state["case"], folder, variable["name"]) if folder else None
        if unit:
            variable["unit"] = unit
            variable["unit_source"] = "file"
    for issue in unit_issues(meta):
        state["issues"].add(issue["level"], issue["code"], **issue["params"])


def step_time(state: dict) -> None:
    """5 시간축: 시각 폴더들. 보여 주는 것은 마지막 시각."""
    times = state["meta"]["foam"]["times"]
    if not times:
        state["meta"]["time"] = None
        return
    state["meta"]["time"] = {"source": "openfoam", "column": None, "distinct": len(times), "min": times[0], "max": times[-1]}
    state["issues"].info("foam_times", count=len(times), shown=times[-1])


def step_preview(state: dict) -> None:
    """6 미리보기: 겉면(셀 값은 그대로)."""
    vtk_steps.step_preview(state)
    state.pop("case", None)
