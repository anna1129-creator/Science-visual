from app.analysis import expressions
from app.datasets.formats import VTK_FORMATS
from app.datasets.issues import DataError
from app.datasets.models import Dataset
from app.errors import api_error


def _component(key: str, count: int, component) -> None:
    """성분 번호가 있는지."""
    if count == 1 and component not in (None, 0):
        raise api_error(422, "component_out_of_range", component=component, components=1)
    if isinstance(component, int) and component >= count:
        raise api_error(422, "component_out_of_range", component=component, components=count)


def _need(state: dict, key: str) -> int:
    """이 단계에서 쓸 수 있는 변수인지. 성분 수를 돌려준다."""
    if key not in state["vars"]:
        raise api_error(422, "unknown_variable", keys=[key])
    return state["vars"][key]


def _calculator(state: dict, step) -> None:
    """식 검사 · 이름 겹침 검사."""
    prefix = f"{step.association}:"
    names = {k[len(prefix):]: c for k, c in state["vars"].items() if k.startswith(prefix) and k[len(prefix):].isidentifier()}
    scalars = {n for n, c in names.items() if c == 1}
    vectors = {n for n, c in names.items() if c == 3}
    try:
        expressions.check(step.expression, scalars, vectors, coordinates=step.association == "point")
    except DataError as exc:
        raise api_error(422, exc.code, **exc.params) from None
    key = f"{step.association}:{step.name}"
    if key in state["vars"]:
        raise api_error(422, "calculator_name_taken", name=step.name)
    state["vars"][key] = 1


def walk_pipeline(dataset: Dataset, pipeline) -> dict:
    """처리 단계를 거치며 쓸 수 있는 변수와 격자 종류를 따라간다(계산 없이)."""
    state = {
        "vars": {v["key"]: v["components"] for v in dataset.meta.get("variables", [])},
        "image": dataset.meta.get("vtk_type") == "ImageData",
    }
    for step in pipeline:
        if step.op == "threshold":
            _component(step.variable, _need(state, step.variable), step.component)
            state["image"] = False
        elif step.op == "calculator":
            _calculator(state, step)
        elif step.op == "resample":
            merged: dict[str, int] = {}
            for key, count in state["vars"].items():
                merged.setdefault("point:" + key.partition(":")[2], count)
            state["vars"] = merged
            state["image"] = True
        elif step.op == "cell_to_point":
            for key, count in list(state["vars"].items()):
                if key.startswith("cell:"):
                    state["vars"].setdefault("point:" + key[5:], count)
    return state


def check_params(dataset: Dataset, params) -> None:
    """계산하기 전에 데이터와 맞는지 확인(빨리, 알아듣게 실패)."""
    if dataset.format not in VTK_FORMATS:
        raise api_error(422, "analysis_needs_vtk", format=dataset.format)
    if dataset.status != "ready" or not dataset.meta:
        raise api_error(409, "dataset_not_ready", status=dataset.status)
    state = walk_pipeline(dataset, params.pipeline)
    kind = params.kind
    if kind in ("slice", "surface"):
        return
    key = params.vector if kind in ("streamlines", "glyphs") else params.variable
    count = _need(state, key)
    if kind in ("streamlines", "glyphs"):
        if count != 3:
            raise api_error(422, "analysis_needs_vector", variable=key)
        if kind == "streamlines" and not key.startswith("point:"):
            raise api_error(422, "analysis_needs_point_data", variable=key)
        return
    _component(key, count, params.component)
    if kind == "contour" and not key.startswith("point:"):
        raise api_error(422, "analysis_needs_point_data", variable=key)
    if kind == "volume" and not state["image"]:
        raise api_error(422, "analysis_needs_image", vtk_type=dataset.meta.get("vtk_type"))
