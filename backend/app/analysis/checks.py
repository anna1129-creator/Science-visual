from app.datasets.formats import VTK_FORMATS
from app.datasets.models import Dataset
from app.errors import api_error


def _variable(dataset: Dataset, key: str) -> dict:
    """메타에서 변수 찾기."""
    for variable in dataset.meta.get("variables", []):
        if variable["key"] == key:
            return variable
    raise api_error(422, "unknown_variable", keys=[key])


def _component(variable: dict, component) -> None:
    """성분 번호가 있는지."""
    count = variable["components"]
    if count == 1 and component not in (None, 0):
        raise api_error(422, "component_out_of_range", component=component, components=1)
    if isinstance(component, int) and component >= count:
        raise api_error(422, "component_out_of_range", component=component, components=count)


def check_params(dataset: Dataset, params) -> None:
    """계산하기 전에 데이터와 맞는지 확인(빨리, 알아듣게 실패)."""
    if dataset.format not in VTK_FORMATS:
        raise api_error(422, "analysis_needs_vtk", format=dataset.format)
    if dataset.status != "ready" or not dataset.meta:
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    kind = params.kind
    if kind == "slice":
        return
    key = params.vector if kind in ("streamlines", "glyphs") else params.variable
    variable = _variable(dataset, key)
    if kind in ("streamlines", "glyphs"):
        if variable["components"] != 3:
            raise api_error(422, "analysis_needs_vector", variable=key)
        if kind == "streamlines" and variable["association"] != "point":
            raise api_error(422, "analysis_needs_point_data", variable=key)
        return
    _component(variable, params.component)
    if kind == "contour" and variable["association"] != "point":
        raise api_error(422, "analysis_needs_point_data", variable=key)
    if kind == "volume" and dataset.meta.get("vtk_type") != "ImageData":
        raise api_error(422, "analysis_needs_image", vtk_type=dataset.meta.get("vtk_type"))
