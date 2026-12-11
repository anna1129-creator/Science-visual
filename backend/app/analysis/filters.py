from __future__ import annotations

import math

import numpy as np

from app.lazy import lazy
from app.datasets.issues import DataError

pv = lazy("pyvista")
vtk = lazy("vtk")

SCALAR = "svs_scalar"
SEED_RNG = 0
INTEGRATORS = {"rk2": 2, "rk4": 4, "rk45": 45}
MAX_STEPS = 2000
INITIAL_STEP = 0.5
TERMINAL_SPEED = 1e-12


def _identifier_arrays(mesh: pv.DataSet, association: str) -> dict[str, np.ndarray]:
    """식에서 쓸 수 있는 이름(파이썬 이름 모양)의 숫자 배열."""
    data = mesh.point_data if association == "point" else mesh.cell_data
    arrays: dict[str, np.ndarray] = {}
    for name in data.keys():
        values = np.asarray(data[name])
        if name.isidentifier() and values.dtype.kind in "biuf":
            values = values.astype(np.float64)
            arrays[name] = values if values.ndim == 1 else values.reshape(values.shape[0], -1)
    return arrays


def calculator(mesh: pv.DataSet, step) -> tuple[pv.DataSet, dict]:
    """식으로 새 변수 계산. 점 값이면 x · y · z 좌표도 쓸 수 있다."""
    from app.analysis.expressions import check, evaluate

    arrays = _identifier_arrays(mesh, step.association)
    if step.association == "point":
        points = np.asarray(mesh.points, dtype=np.float64)
        for i, axis in enumerate(("x", "y", "z")):
            arrays.setdefault(axis, points[:, i])
    scalars = {k for k, v in arrays.items() if v.ndim == 1}
    vectors = {k for k, v in arrays.items() if v.ndim == 2 and v.shape[1] == 3}
    check(step.expression, scalars, vectors, coordinates=step.association == "point")
    count = mesh.n_points if step.association == "point" else mesh.n_cells
    values = evaluate(step.expression, arrays, count)
    result = mesh.copy(deep=False)
    (result.point_data if step.association == "point" else result.cell_data)[step.name] = values
    method = {
        "step": "calculator",
        "output": f"{step.association}:{step.name}",
        "expression": step.expression,
        "values": "computed with numpy float64; division by zero gives inf or NaN, not hidden",
        "nonfinite": int((~np.isfinite(values)).sum()),
    }
    return result, method


def resample(mesh: pv.DataSet, step) -> tuple[pv.DataSet, dict]:
    """정규 격자로 다시 표본. 데이터 밖의 격자점은 NaN."""
    sampler = vtk.vtkResampleToImage()
    sampler.SetInputDataObject(mesh)
    sampler.SetSamplingDimensions(*step.dimensions)
    sampler.UseInputBoundsOn()
    sampler.Update()
    image = pv.wrap(sampler.GetOutput())
    mask_name = "vtkValidPointMask"
    valid = np.asarray(image.point_data[mask_name]).astype(bool) if mask_name in image.point_data.keys() else None
    outside = 0
    for name in list(image.point_data.keys()):
        if name == mask_name or name.startswith("vtk"):
            continue
        values = np.asarray(image.point_data[name]).astype(np.float64)
        if valid is not None:
            values[~valid] = np.nan
        image.point_data[name] = values
    if valid is not None:
        outside = int((~valid).sum())
        del image.point_data[mask_name]
    method = {
        "step": "resample",
        "filter": "vtkResampleToImage",
        "dimensions": list(step.dimensions),
        "values": "point values linearly interpolated inside cells; cell values taken from the containing cell",
        "outside_points": outside,
        "outside_values": "NaN",
    }
    return image, method


def cell_to_point(mesh: pv.DataSet, step) -> tuple[pv.DataSet, dict]:
    """셀 값을 이웃 셀 평균으로 점에 옮긴다."""
    result = mesh.cell_data_to_point_data(pass_cell_data=True)
    method = {"step": "cell_to_point", "filter": "vtkCellDataToPointData", "values": "averaged over the cells around each point"}
    return result, method


def threshold_step(mesh: pv.DataSet, step) -> tuple[pv.DataSet, dict]:
    """처리 단계 Threshold."""
    result, method = threshold(mesh, step)
    return result, {"step": "threshold", **method}


STEPS = {"threshold": threshold_step, "calculator": calculator, "resample": resample, "cell_to_point": cell_to_point}


def apply_pipeline(mesh: pv.DataSet, pipeline) -> tuple[pv.DataSet, list[dict]]:
    """처리 단계를 차례로. 단계마다 방법을 기록한다."""
    methods = []
    for step in pipeline:
        mesh, method = STEPS[step.op](mesh, step)
        methods.append(method)
        if mesh.n_points == 0:
            raise DataError("pipeline_empty", step=step.op, index=len(methods))
    return mesh, methods


def surface(mesh: pv.DataSet, params) -> tuple[pv.DataSet, dict]:
    """처리 결과를 그대로 보인다."""
    return mesh, {"filter": "none", "values": "processed data shown as is"}


def split_key(key: str) -> tuple[str, str]:
    """'point:U' → ('point', 'U')."""
    association, _, name = key.partition(":")
    return association, name


def array_of(mesh: pv.DataSet, key: str) -> np.ndarray:
    """변수 값(개수, 성분) float64."""
    association, name = split_key(key)
    data = mesh.point_data if association == "point" else mesh.cell_data
    if name not in data.keys():
        raise DataError("analysis_variable_missing", variable=key)
    values = np.asarray(data[name], dtype=np.float64)
    return values.reshape(values.shape[0], -1)


def scalar_values(mesh: pv.DataSet, key: str, component) -> tuple[np.ndarray, str]:
    """스칼라 하나로. 벡터에서 성분을 안 골랐으면 크기(계산)."""
    values = array_of(mesh, key)
    count = values.shape[1]
    if count == 1:
        if component not in (None, 0):
            raise DataError("component_out_of_range", component=component, components=1)
        return values[:, 0], "copied"
    if component is None or component == "magnitude":
        return np.sqrt(np.sum(values**2, axis=1)), "magnitude=sqrt(sum(component^2))"
    if component >= count:
        raise DataError("component_out_of_range", component=component, components=count)
    return values[:, component], f"component {component}"


def with_scalar(mesh: pv.DataSet, key: str, component) -> tuple[pv.DataSet, str, str]:
    """계산용 스칼라를 붙인 얕은 사본(원본 데이터는 그대로)."""
    association, _ = split_key(key)
    values, how = scalar_values(mesh, key, component)
    copy = mesh.copy(deep=False)
    target = copy.point_data if association == "point" else copy.cell_data
    target[SCALAR] = values
    return copy, association, how


def _drop(result: pv.DataSet, name: str) -> pv.DataSet:
    """계산용 배열 떼기."""
    for data in (result.point_data, result.cell_data):
        if name in data.keys():
            del data[name]
    return result


def threshold(mesh: pv.DataSet, params) -> tuple[pv.DataSet, dict]:
    """값이 범위 안인 셀만. 값은 복사(보간 없음)."""
    work, association, how = with_scalar(mesh, params.variable, params.component)
    result = work.threshold(value=(params.lower, params.upper), scalars=SCALAR, preference=association, all_scalars=True)
    rule = "cell kept only when all its points are in range" if association == "point" else "cell value in range"
    method = {
        "filter": "vtkThreshold",
        "variable": params.variable,
        "scalar": how,
        "range": [params.lower, params.upper],
        "rule": rule,
        "values": "copied from the original cells and points (no interpolation)",
    }
    return _drop(result, SCALAR), method


def contour(mesh: pv.DataSet, params) -> tuple[pv.DataSet, dict]:
    """등값면. 다른 점 값은 셀 모서리를 따라 선형 보간된다."""
    association, _ = split_key(params.variable)
    if association != "point":
        raise DataError("analysis_needs_point_data", variable=params.variable)
    work, _, how = with_scalar(mesh, params.variable, params.component)
    result = work.contour(isosurfaces=list(params.values), scalars=SCALAR, compute_scalars=True, method="contour")
    if SCALAR in result.point_data.keys():
        result.point_data["isovalue"] = np.asarray(result.point_data[SCALAR])
    method = {
        "filter": "vtkContourFilter",
        "variable": params.variable,
        "scalar": how,
        "isovalues": list(params.values),
        "values": "other point values linearly interpolated along cell edges",
    }
    return _drop(result, SCALAR), method


def slice_plane(mesh: pv.DataSet, params) -> tuple[pv.DataSet, dict]:
    """평면 단면. 점 값은 셀 안에서 선형 보간, 셀 값은 잘린 셀에서 복사."""
    length = math.sqrt(sum(v * v for v in params.normal))
    normal = [v / length for v in params.normal]
    result = mesh.slice(normal=normal, origin=list(params.origin), generate_triangles=True)
    method = {
        "filter": "vtkCutter",
        "origin": list(params.origin),
        "normal": normal,
        "values": "point values linearly interpolated inside cut cells; cell values copied from the cut cell",
    }
    return result, method


def seed_points(seed) -> np.ndarray:
    """시작점. 구는 고정 난수 시드로 고르게, 선은 같은 간격."""
    if seed.kind == "line":
        return np.linspace(np.asarray(seed.start, float), np.asarray(seed.end, float), seed.count)
    rng = np.random.default_rng(SEED_RNG)
    directions = rng.normal(size=(seed.count, 3))
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    radii = seed.radius * rng.random(seed.count) ** (1 / 3)
    return np.asarray(seed.center, float) + directions * radii[:, None]


def _vector_name(mesh: pv.DataSet, key: str, need_point: bool) -> str:
    """3성분 벡터인지 확인."""
    association, name = split_key(key)
    if need_point and association != "point":
        raise DataError("analysis_needs_point_data", variable=key)
    if array_of(mesh, key).shape[1] != 3:
        raise DataError("analysis_needs_vector", variable=key)
    return name


def _diagonal(mesh: pv.DataSet) -> float:
    """범위 대각선 길이."""
    b = mesh.bounds
    return math.sqrt((b[1] - b[0]) ** 2 + (b[3] - b[2]) ** 2 + (b[5] - b[4]) ** 2) or 1.0


def streamlines(mesh: pv.DataSet, params) -> tuple[pv.DataSet, dict]:
    """벡터장을 따라 적분. 셀 안의 벡터는 점 값에서 보간된다."""
    name = _vector_name(mesh, params.vector, need_point=True)
    source = pv.PolyData(seed_points(params.seed))
    max_length = params.max_length or _diagonal(mesh)
    result = mesh.streamlines_from_source(
        source,
        vectors=name,
        integrator_type=INTEGRATORS[params.integrator],
        integration_direction=params.direction,
        initial_step_length=INITIAL_STEP,
        step_unit="cl",
        max_steps=MAX_STEPS,
        terminal_speed=TERMINAL_SPEED,
        compute_vorticity=False,
        interpolator_type="point",
        max_length=max_length,
    )
    method = {
        "filter": "vtkStreamTracer",
        "vector": params.vector,
        "integrator": params.integrator.upper(),
        "direction": params.direction,
        "max_length": max_length,
        "initial_step_length": f"{INITIAL_STEP} cell length",
        "max_steps": MAX_STEPS,
        "terminal_speed": TERMINAL_SPEED,
        "seed": {**params.seed.model_dump(), "rng_seed": SEED_RNG if params.seed.kind == "sphere" else None},
        "values": "vector field interpolated inside cells from point values along each path",
    }
    return result, method


def glyph_points(mesh: pv.DataSet, params) -> tuple[dict, dict]:
    """화살표 위치와 벡터. 점 값은 그대로, 셀 값은 셀 중심(점들의 평균)에."""
    _vector_name(mesh, params.vector, need_point=False)
    association, _ = split_key(params.vector)
    vectors = array_of(mesh, params.vector)
    if association == "point":
        positions = np.asarray(mesh.points, dtype=np.float64)
        where = "original points"
    else:
        positions = np.asarray(mesh.cell_centers().points, dtype=np.float64)
        where = "cell centers (mean of the cell's points)"
    finite = np.isfinite(positions).all(axis=1) & np.isfinite(vectors).all(axis=1)
    rows = np.nonzero(finite)[0]
    total = int(rows.size)
    stride = max(1, math.ceil(total / params.max_count)) if total > params.max_count else 1
    rows = rows[::stride]
    method = {
        "glyph": "arrow",
        "vector": params.vector,
        "positions": where,
        "stride": stride,
        "values": "vectors copied (no interpolation)",
    }
    return {"positions": positions[rows], "vectors": vectors[rows], "stride": stride, "total": total, "skipped": int((~finite).sum())}, method


def volume_grid(mesh: pv.DataSet, params, max_voxels: int) -> tuple[dict, dict]:
    """ImageData 값 격자. 넘치면 같은 간격으로 건너뛴다(보간 없음)."""
    if not isinstance(mesh, pv.ImageData):
        raise DataError("analysis_needs_image", vtk_type=type(mesh).__name__)
    association, _ = split_key(params.variable)
    values, how = scalar_values(mesh, params.variable, params.component)
    dims = np.asarray(mesh.dimensions, dtype=int)
    spacing = np.asarray(mesh.spacing, dtype=float)
    origin = np.asarray(mesh.origin, dtype=float)
    if association == "cell":
        dims = np.maximum(dims - 1, 1)
        origin = origin + spacing / 2
    grid = values.reshape(int(dims[2]), int(dims[1]), int(dims[0]))
    total = grid.size
    stride = 1
    if total > max_voxels:
        stride = math.ceil((total / max_voxels) ** (1 / 3))
        grid = grid[::stride, ::stride, ::stride]
    shape = [int(grid.shape[2]), int(grid.shape[1]), int(grid.shape[0])]
    method = {
        "grid": "ImageData",
        "variable": params.variable,
        "scalar": how,
        "association": association,
        "stride": stride,
        "values": "copied grid values (no resampling)",
    }
    return {
        "values": np.ascontiguousarray(grid).reshape(-1),
        "dimensions": shape,
        "spacing": (spacing * stride).tolist(),
        "origin": origin.tolist(),
        "association": association,
        "stride": stride,
        "total": int(total),
    }, method
