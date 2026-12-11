from __future__ import annotations

import numpy as np

from app.lazy import lazy
from app.datasets import display
from app.datasets import vtk_reader as reader
from app.datasets.issues import DataError
from app.datasets.stats import array_stats, bounds_of
from app.db import utcnow

pv = lazy("pyvista")


def manifest(kind: str, sha: str, method: dict, **fields) -> dict:
    """계산 결과 표시 정보. kind: mesh | lines | points | glyphs | volume | empty."""
    base = {
        "kind": kind,
        "point_count": 0,
        "triangle_count": 0,
        "segment_count": 0,
        "glyph_count": 0,
        "points_total": 0,
        "stride": 1,
        "bounds": None,
        "origin": [0.0, 0.0, 0.0],
        "variables": [],
        "volume": None,
        "method": method,
        "precision": display.PRECISION,
        "source_sha256": sha,
        "derived_at": utcnow().isoformat(),
    }
    unknown = set(fields) - set(base)
    if unknown:
        raise ValueError(f"unknown fields {sorted(unknown)}")
    return {**base, **fields}


def _variables(datasets: list[tuple[str, object]]) -> tuple[dict, list[dict]]:
    """(association, 배열 모음) → v{i} 배열과 변수 목록(계산용 · VTK 내부 배열 제외)."""
    arrays: dict[str, np.ndarray] = {}
    variables: list[dict] = []
    for association, data in datasets:
        for name in data.keys():
            if name.startswith("vtk") or name == "svs_scalar":
                continue
            values = np.asarray(data[name])
            stats = array_stats(values)
            if stats is None:
                continue
            index = len(variables)
            arrays[f"v{index}"] = display.as_display(values)
            variables.append(
                {
                    "key": f"{association}:{name}",
                    "name": name,
                    "association": association,
                    "components": stats["components"],
                    "index": index,
                    "min": stats["min"],
                    "max": stats["max"],
                    **({"magnitude": stats["magnitude"]} if "magnitude" in stats else {}),
                }
            )
    return arrays, variables


def _segments(poly: pv.PolyData) -> np.ndarray:
    """polyline 들 → 선분 (시작, 끝) 번호."""
    lines = np.asarray(poly.lines)
    parts = []
    i = 0
    while i < lines.size:
        n = int(lines[i])
        ids = lines[i + 1 : i + 1 + n]
        if n > 1:
            parts.append(np.column_stack([ids[:-1], ids[1:]]))
        i += n + 1
    return np.concatenate(parts).astype(np.uint32) if parts else np.empty((0, 2), np.uint32)


def dataset_payload(result: pv.DataSet, sha: str, method: dict, triangle_limit: int) -> tuple[dict, dict]:
    """계산된 VTK 결과 → 표시 배열. 면이 있으면 삼각형, 선만 있으면 선분, 아니면 점."""
    if result.n_points == 0:
        return {}, manifest("empty", sha, method)
    shell = reader.surface(result)
    if reader.has_faces(shell):
        tri = reader.triangles(shell)
        if tri.n_cells > triangle_limit:
            raise DataError("analysis_too_large", triangles=int(tri.n_cells), limit=triangle_limit)
        points = np.asarray(tri.points, dtype=np.float64)
        origin = display.origin_of(points)
        arrays, variables = _variables([("point", tri.point_data), ("cell", tri.cell_data)])
        arrays["positions"] = display.positions(points, origin)
        arrays["triangles"] = np.asarray(tri.faces).reshape(-1, 4)[:, 1:].astype(np.uint32)
        return arrays, manifest(
            "mesh", sha, method, point_count=int(tri.n_points), triangle_count=int(tri.n_cells),
            bounds=bounds_of(points), origin=origin, variables=variables,
        )
    poly = shell if isinstance(shell, pv.PolyData) else shell.extract_surface()
    points = np.asarray(poly.points, dtype=np.float64)
    origin = display.origin_of(points)
    arrays, variables = _variables([("point", poly.point_data)])
    arrays["positions"] = display.positions(points, origin)
    if poly.GetNumberOfLines():
        segments = _segments(poly)
        arrays["segments"] = segments
        return arrays, manifest(
            "lines", sha, method, point_count=int(poly.n_points), segment_count=int(len(segments)),
            bounds=bounds_of(points), origin=origin, variables=variables,
        )
    return arrays, manifest(
        "points", sha, method, point_count=int(poly.n_points), bounds=bounds_of(points), origin=origin, variables=variables,
    )


def glyph_payload(result: dict, key: str, sha: str, method: dict) -> tuple[dict, dict]:
    """화살표: 위치와 벡터(v0)."""
    positions = result["positions"]
    if len(positions) == 0:
        return {}, manifest("empty", sha, method)
    origin = display.origin_of(positions)
    stats = array_stats(result["vectors"])
    name = key.partition(":")[2]
    variable = {
        "key": key,
        "name": name,
        "association": "point",
        "components": 3,
        "index": 0,
        "min": stats["min"],
        "max": stats["max"],
        "magnitude": stats["magnitude"],
    }
    arrays = {"positions": display.positions(positions, origin), "v0": display.as_display(result["vectors"])}
    return arrays, manifest(
        "glyphs", sha, method, point_count=len(positions), glyph_count=len(positions), points_total=result["total"],
        stride=result["stride"], bounds=bounds_of(positions), origin=origin, variables=[variable],
    )


def volume_payload(result: dict, key: str, sha: str, method: dict) -> tuple[dict, dict]:
    """볼륨: 격자 값과 모양."""
    values = result["values"]
    stats = array_stats(values)
    dims, spacing, origin = result["dimensions"], result["spacing"], result["origin"]
    bounds = []
    for axis in range(3):
        bounds += [origin[axis], origin[axis] + spacing[axis] * (dims[axis] - 1)]
    name = key.partition(":")[2]
    variable = {
        "key": key, "name": name, "association": result["association"], "components": 1, "index": 0,
        "min": stats["min"], "max": stats["max"],
    }
    volume = {k: result[k] for k in ("dimensions", "spacing", "origin", "association", "stride")}
    return {"volume": values.astype(np.float32)}, manifest(
        "volume", sha, method, point_count=int(values.size), points_total=result["total"], stride=result["stride"],
        bounds=bounds, variables=[variable], volume=volume,
    )
