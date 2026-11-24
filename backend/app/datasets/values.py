import numpy as np

from app.analysis.filters import array_of
from app.datasets import csv_reader
from app.datasets import vtk_reader
from app.datasets.issues import DataError, Issues
from app.datasets.models import Dataset

TUKEY_K = 1.5
Z_LIMIT = 3.0


def original_values(path, dataset: Dataset, key: str) -> np.ndarray:
    """원본 파일에서 변수 값 전체(표시용 표본이 아니라)."""
    if dataset.format == "csv":
        text, _ = csv_reader.decode(path.read_bytes())
        parsed = csv_reader.parse(text, dataset.meta["delimiter"], Issues())
        name = key.partition(":")[2]
        for column in parsed.columns:
            if column.name == name:
                return column.values.reshape(-1, 1)
        raise DataError("analysis_variable_missing", variable=key)
    mesh, _ = vtk_reader.read_mesh(path, dataset.format)
    return array_of(mesh, key)


def outlier_report(values: np.ndarray, component) -> dict:
    """사분위 범위(Tukey) · z 점수로 이상값 개수. 판단은 사람이, 기준과 숫자만 보여 준다."""
    table = np.asarray(values, dtype=np.float64).reshape(values.shape[0], -1)
    if table.shape[1] > 1 and component in (None, "magnitude"):
        scalar = np.sqrt(np.sum(table**2, axis=1))
        how = "magnitude"
    else:
        c = 0 if component in (None, "magnitude") else int(component)
        if c >= table.shape[1]:
            raise DataError("component_out_of_range", component=c, components=table.shape[1])
        scalar = table[:, c]
        how = f"component {c}" if table.shape[1] > 1 else "value"
    nan = int(np.isnan(scalar).sum())
    inf = int(np.isinf(scalar).sum())
    finite = scalar[np.isfinite(scalar)]
    report = {
        "values": how,
        "count": int(scalar.size),
        "finite": int(finite.size),
        "nan": nan,
        "inf": inf,
        "method": f"Tukey fences: below Q1-{TUKEY_K}*IQR or above Q3+{TUKEY_K}*IQR; z-score |z| > {Z_LIMIT}",
    }
    if finite.size == 0:
        return {**report, "q1": None, "q3": None, "lower": None, "upper": None, "below": 0, "above": 0, "z_count": 0}
    q1, median, q3 = (float(v) for v in np.percentile(finite, [25, 50, 75]))
    iqr = q3 - q1
    lower, upper = q1 - TUKEY_K * iqr, q3 + TUKEY_K * iqr
    std = float(finite.std())
    z_count = int((np.abs(finite - finite.mean()) > Z_LIMIT * std).sum()) if std > 0 else 0
    return {
        **report,
        "min": float(finite.min()),
        "max": float(finite.max()),
        "q1": q1,
        "median": median,
        "q3": q3,
        "lower": lower,
        "upper": upper,
        "below": int((finite < lower).sum()),
        "above": int((finite > upper).sum()),
        "z_count": z_count,
    }
