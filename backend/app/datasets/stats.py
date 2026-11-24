import numpy as np


def _limits(column: np.ndarray) -> tuple[float | None, float | None]:
    """유한한 값의 최소 · 최대."""
    if column.size == 0:
        return None, None
    return float(column.min()), float(column.max())


def array_stats(values) -> dict | None:
    """숫자 배열 통계. 원래 정밀도를 잃지 않게 float64 로 계산."""
    array = np.asarray(values)
    if array.dtype.kind not in "biuf" or array.ndim == 0:
        return None
    table = array.reshape(array.shape[0], -1).astype(np.float64, copy=False)
    finite = np.isfinite(table)
    mins, maxs = [], []
    for c in range(table.shape[1]):
        low, high = _limits(table[finite[:, c], c])
        mins.append(low)
        maxs.append(high)
    stats = {
        "components": int(table.shape[1]),
        "dtype": str(array.dtype),
        "count": int(table.shape[0]),
        "min": mins,
        "max": maxs,
        "nan_count": int(np.isnan(table).any(axis=1).sum()),
        "inf_count": int(np.isinf(table).any(axis=1).sum()),
    }
    if table.shape[1] > 1:
        rows = table[finite.all(axis=1)]
        low, high = _limits(np.sqrt(np.sum(rows**2, axis=1)))
        stats["magnitude"] = {"min": low, "max": high}
    return stats


def bounds_of(points: np.ndarray) -> list[float] | None:
    """유한한 점의 범위 [xmin, xmax, ymin, ymax, zmin, zmax]."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    pts = pts[np.isfinite(pts).all(axis=1)]
    if pts.size == 0:
        return None
    lows, highs = pts.min(axis=0), pts.max(axis=0)
    return [float(v) for pair in zip(lows, highs) for v in pair]


def is_degenerate(bounds: list[float] | None) -> bool:
    """세 방향 모두 폭이 0 인지."""
    if not bounds:
        return False
    return all(bounds[i + 1] - bounds[i] == 0 for i in (0, 2, 4))
