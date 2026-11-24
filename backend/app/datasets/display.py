import math
import os
from pathlib import Path

import numpy as np

from app.datasets.stats import bounds_of
from app.db import utcnow

PRECISION = "float32"
POINTS_METHOD = "original points; values copied without interpolation; stored as float32 relative to origin"
MESH_METHOD = (
    "vtkDataSetSurfaceFilter (nonlinear_subdivision=0) + vtkTriangleFilter; "
    "point and cell values copied without interpolation; stored as float32 relative to origin"
)


def stride_for(count: int, limit: int) -> int:
    """한도를 넘으면 몇 개마다 하나씩 보일지."""
    return max(1, math.ceil(count / limit)) if count > limit else 1


def origin_of(points: np.ndarray) -> list[float]:
    """범위의 가운데. 큰 좌표를 float32 로 옮길 때 정밀도를 지키려고 뺀다."""
    bounds = bounds_of(points)
    if bounds is None:
        return [0.0, 0.0, 0.0]
    return [(bounds[i] + bounds[i + 1]) / 2 for i in (0, 2, 4)]


def as_display(values) -> np.ndarray:
    """값을 (개수, 성분) float32 로."""
    array = np.asarray(values)
    return array.reshape(array.shape[0], -1).astype(np.float32)


def positions(points: np.ndarray, origin: list[float]) -> np.ndarray:
    """원점을 뺀 float32 좌표."""
    return (np.asarray(points, dtype=np.float64) - np.asarray(origin)).astype(np.float32)


def save(path: Path, arrays: dict[str, np.ndarray]) -> None:
    """반쯤 쓴 파일이 남지 않게 임시 파일 뒤 바꿔치기."""
    tmp = path.with_name("display.tmp.npz")
    np.savez(tmp, **arrays)
    os.replace(tmp, path)


def clear(path: Path) -> None:
    """예전 표시 파일 지우기."""
    path.unlink(missing_ok=True)


def manifest(kind: str, sha256: str, **fields) -> dict:
    """표시 정보. kind: mesh | points | molecule | bbox | none."""
    base = {
        "kind": kind,
        "point_count": 0,
        "triangle_count": 0,
        "bond_count": 0,
        "points_total": 0,
        "stride": 1,
        "skipped": 0,
        "bounds": None,
        "origin": [0.0, 0.0, 0.0],
        "planar": False,
        "time_steps": None,
        "variables": [],
        "method": None,
        "precision": PRECISION,
        "reason": None,
        "source_sha256": sha256,
        "derived_at": utcnow().isoformat(),
    }
    unknown = set(fields) - set(base)
    if unknown:
        raise ValueError(f"unknown display fields {sorted(unknown)}")
    return {**base, **fields}


def display_variable(variable: dict, index: int) -> dict:
    """표시 파일 안 v{index} 에 담긴 변수."""
    return {
        "key": variable["key"],
        "name": variable["name"],
        "association": variable["association"],
        "components": variable["components"],
        "index": index,
    }
