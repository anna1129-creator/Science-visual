import numpy as np
from fastapi import Response

from app.errors import api_error

MAGNITUDE_METHOD = "magnitude=sqrt(sum(component^2)) of displayed float32 values"


def binary(array: np.ndarray, dtype: str, derived_at: str, **headers) -> Response:
    """작은 끝(little-endian) 이진 응답."""
    data = np.ascontiguousarray(array, dtype=np.dtype(dtype).newbyteorder("<"))
    extra = {f"X-SVS-{k.replace('_', '-').title()}": str(v) for k, v in headers.items()}
    extra["X-SVS-Derived-At"] = derived_at
    return Response(content=data.tobytes(), media_type="application/octet-stream", headers=extra)


def select_component(values: np.ndarray, component: str) -> tuple[np.ndarray, str]:
    """all · 성분 하나 · 크기. 크기는 계산이므로 방법을 돌려준다."""
    if component == "magnitude":
        if values.shape[1] < 2:
            raise api_error(422, "magnitude_needs_vector")
        return np.sqrt(np.sum(values.astype(np.float64) ** 2, axis=1, keepdims=True)), MAGNITUDE_METHOD
    if component != "all":
        c = int(component)
        if c >= values.shape[1]:
            raise api_error(422, "component_out_of_range", component=c, components=values.shape[1])
        return values[:, c : c + 1], "copied"
    return values, "copied"


def step_rows(data, time_steps: dict | None, time_index: int) -> np.ndarray | None:
    """CSV 여러 시각: 고른 시각의 행만. 시각이 없으면 None(전부)."""
    if not time_steps:
        if time_index:
            raise api_error(422, "time_index_out_of_range", time_index=time_index, steps=1)
        return None
    if time_index >= len(time_steps["values"]):
        raise api_error(422, "time_index_out_of_range", time_index=time_index, steps=len(time_steps["values"]))
    return np.nonzero(data["steps"] == time_index)[0]
