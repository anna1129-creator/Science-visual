import math
import re
import unicodedata
from dataclasses import dataclass, field

from app.assistant import lexicon as words
from app.datasets.models import Dataset
from app.projects.scene import Scene, SceneObject

NUMBER = re.compile(r"(?<![A-Za-z0-9_.])[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?(?![A-Za-z0-9_])")
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
AXIS = re.compile(r"(?<![A-Za-z])([xyz])(?![A-Za-z])", re.IGNORECASE)
VOLUME_RENDER = re.compile(r"volume[ -]?render\w*|볼륨 ?렌더\w*|体渲染|ボリューム ?レンダ\w*")
WHITE_HEX = "#ffffff"
DARK_HEX = "#0d1117"
SEED_COUNT = 50


@dataclass
class Context:
    """계획을 세우는 데 필요한 것."""

    datasets: list[Dataset]
    scene: Scene
    selected: SceneObject | None


@dataclass
class Result:
    """만든 계획."""

    actions: list[dict] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)

    def note(self, code: str, **params) -> None:
        """안내 하나."""
        self.notes.append({"code": code, "params": params})


def normalize(text: str) -> str:
    """전각 · 대소문자 정리."""
    return unicodedata.normalize("NFKC", text).lower()


def has(text: str, choices) -> bool:
    """낱말이 있는지. 영문은 낱말 경계로, 한중일 글자는 포함 여부로."""
    for word in choices:
        if word.isascii() and re.match(r"^[a-z0-9 \-]+$", word):
            if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?:s|es)?(?![a-z0-9])", text):
                return True
        elif word in text:
            return True
    return False


def numbers(text: str) -> list[float]:
    """글 속 숫자(4k 같은 것은 뺀다)."""
    return [float(m) for m in NUMBER.findall(text)]


def color_map(text: str) -> str | None:
    """색 지도 낱말."""
    for name in words.NAMED_MAPS:
        if name in text:
            return name
    if has(text, words.BLUE) and has(text, words.RED):
        return "coolwarm"
    if has(text, words.GRAY):
        return "grayscale"
    if has(text, words.HEAT):
        return "inferno"
    return None


def _variables(dataset: Dataset) -> list[dict]:
    """데이터의 변수(시간 열은 뺀다)."""
    meta = dataset.meta or {}
    time_column = (meta.get("time") or {}).get("column")
    return [v for v in meta.get("variables", []) if v["name"] != time_column]


def find_variable(text: str, original: str, dataset: Dataset, want_vector: bool | None = None) -> dict | None:
    """글에 나온 변수 이름 → 물리량 낱말 순서로 찾기."""
    variables = _variables(dataset)
    if want_vector is not None:
        variables = [v for v in variables if (v["components"] == 3) == want_vector]
    tokens = set(TOKEN.findall(original))
    for v in variables:
        if v["name"] in tokens:
            return v
    lowered = {t.lower() for t in tokens}
    for v in variables:
        if len(v["name"]) > 1 and v["name"].lower() in lowered:
            return v
    for phrases, names in words.QUANTITIES.values():
        if has(text, phrases):
            for v in variables:
                if v["name"].lower() in names:
                    return v
    return None


def target_dataset(text: str, ctx: Context, result: Result) -> Dataset | None:
    """고른 물체의 데이터 → 글에 나온 파일 이름 → 데이터가 하나뿐이면 그것."""
    if ctx.selected is not None and ctx.selected.data is not None:
        for d in ctx.datasets:
            if d.id == ctx.selected.data.dataset_id:
                return d
    for d in ctx.datasets:
        if d.filename.lower() in text:
            return d
    if len(ctx.datasets) == 1:
        return ctx.datasets[0]
    if not ctx.datasets:
        result.note("assistant.no_dataset")
    else:
        result.note("assistant.choose_dataset", files=[d.filename for d in ctx.datasets])
    return None


def _range(variable: dict) -> tuple[float, float]:
    """원본 범위(벡터는 크기)."""
    if variable["components"] > 1:
        low, high = (variable.get("magnitude") or {}).get("min"), (variable.get("magnitude") or {}).get("max")
    else:
        low, high = variable["min"][0], variable["max"][0]
    return (low if low is not None else 0.0), (high if high is not None else 1.0)


def _center(dataset: Dataset) -> list[float]:
    """범위 가운데."""
    b = (dataset.meta or {}).get("bounds") or [0, 0, 0, 0, 0, 0]
    return [(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2]


def _diagonal(dataset: Dataset) -> float:
    """범위 대각선."""
    b = (dataset.meta or {}).get("bounds") or [0, 1, 0, 1, 0, 1]
    return math.sqrt((b[1] - b[0]) ** 2 + (b[3] - b[2]) ** 2 + (b[5] - b[4]) ** 2) or 1.0


def _component(variable: dict):
    """벡터면 크기."""
    return "magnitude" if variable["components"] > 1 else None


def _display_target(ctx: Context, dataset: Dataset) -> SceneObject | None:
    """이 데이터를 보이는 물체(고른 것 우선)."""
    if ctx.selected is not None and ctx.selected.type == "dataset" and ctx.selected.data.dataset_id == dataset.id:
        return ctx.selected
    for obj in ctx.scene.objects:
        if obj.type == "dataset" and obj.data.dataset_id == dataset.id:
            return obj
    return None


def _threshold_bounds(text: str, nums: list[float], low: float, high: float) -> tuple[float, float] | None:
    """'N 이상' · 'N 이하' · 'a 와 b 사이'."""
    if len(nums) >= 2 and has(text, words.BETWEEN):
        a, b = sorted(nums[:2])
        return a, b
    if nums and has(text, words.ABOVE):
        return nums[0], max(high, nums[0])
    if nums and has(text, words.BELOW):
        return min(low, nums[0]), nums[0]
    return None


def _analysis(kind: str, text: str, original: str, dataset: Dataset, ctx: Context, result: Result, cmap) -> None:
    """계산 명령 하나."""
    meta = dataset.meta or {}
    vtk = dataset.format in ("vtk", "vtu", "vtp", "vti")
    if not vtk:
        result.note("assistant.needs_vtk", kind=kind, filename=dataset.filename)
        return
    nums = numbers(text)
    if kind in ("streamlines", "glyphs"):
        vector = find_variable(text, original, dataset, want_vector=True) or next(
            (v for v in _variables(dataset) if v["components"] == 3 and (kind == "glyphs" or v["association"] == "point")), None
        )
        if vector is None or (kind == "streamlines" and vector["association"] != "point"):
            result.note("assistant.needs_vector", kind=kind)
            return
        if kind == "streamlines":
            params = {
                "kind": kind, "vector": vector["key"], "direction": "both", "integrator": "rk4", "max_length": None,
                "seed": {"kind": "sphere", "center": _center(dataset), "radius": _diagonal(dataset) * 0.1, "count": SEED_COUNT},
            }
        else:
            params = {"kind": kind, "vector": vector["key"], "max_count": 2000}
        result.actions.append(
            {"type": "add_analysis", "dataset_id": dataset.id, "params": params, "variable": vector["key"], "component": "magnitude", "color_map": cmap}
        )
        return
    if kind == "slice":
        axis_match = AXIS.search(original)
        axis = axis_match.group(1).lower() if axis_match else "x"
        normal = [1.0 if a == axis else 0.0 for a in "xyz"]
        origin = _center(dataset)
        if nums:
            origin["xyz".index(axis)] = nums[0]
        variable = find_variable(text, original, dataset)
        result.actions.append(
            {
                "type": "add_analysis", "dataset_id": dataset.id, "params": {"kind": "slice", "origin": origin, "normal": normal},
                "variable": variable["key"] if variable else None, "component": _component(variable) if variable else None, "color_map": cmap,
            }
        )
        return
    variable = find_variable(text, original, dataset, want_vector=None)
    if kind == "contour":
        variable = variable if variable and variable["association"] == "point" else next(
            (v for v in _variables(dataset) if v["association"] == "point"), None
        )
    variable = variable or next(iter(_variables(dataset)), None)
    if variable is None:
        result.note("assistant.no_variables", filename=dataset.filename)
        return
    low, high = _range(variable)
    component = _component(variable)
    if kind == "contour":
        values = nums[:20] or [low + (high - low) / 2]
        params = {"kind": "contour", "variable": variable["key"], "component": component, "values": values}
    elif kind == "threshold":
        bounds = _threshold_bounds(text, nums, low, high) or (low + (high - low) / 2, high)
        params = {"kind": "threshold", "variable": variable["key"], "component": component, "lower": bounds[0], "upper": bounds[1]}
    else:
        if meta.get("vtk_type") != "ImageData":
            result.note("assistant.volume_needs_image", vtk_type=meta.get("vtk_type"))
            return
        params = {"kind": "volume", "variable": variable["key"], "component": component}
    result.actions.append(
        {"type": "add_analysis", "dataset_id": dataset.id, "params": params, "variable": variable["key"], "component": component, "color_map": cmap}
    )


def plan(text: str, ctx: Context) -> Result:
    """명령 한 줄 → 실행 계획. 계산은 하지 않는다."""
    original = unicodedata.normalize("NFKC", text)
    t = normalize(text)
    result = Result()
    cmap = color_map(t)

    if has(t, words.HELP):
        result.note("assistant.help")
    if has(VOLUME_RENDER.sub(" ", t), words.RENDER):
        result.note("assistant.unsupported", feature="render", phase=4)
    if has(t, words.ANIMATION):
        result.note("assistant.unsupported", feature="animation", phase=4)
        result.note("assistant.time_hint")
    if has(t, words.FIGURE):
        result.note("assistant.unsupported", feature="figure", phase=5)
    if has(t, words.PARTICLE):
        result.note("assistant.unsupported", feature="particle_tracing", phase=4)
    if has(t, words.VORTICITY):
        result.note("assistant.not_implemented", feature="vorticity")

    style = "paper" if has(t, words.PAPER) else "presentation" if has(t, words.PRESENTATION) else "cinematic" if has(t, words.CINEMATIC) else None
    if style:
        result.actions.append({"type": "style", "name": style})
    view: dict = {}
    if has(t, words.BACKGROUND):
        if has(t, words.WHITE):
            view["background"] = WHITE_HEX
        elif has(t, words.DARK):
            view["background"] = DARK_HEX
    if has(t, words.GRID):
        view["grid"] = not has(t, words.OFF)
    if has(t, words.AXES):
        view["axes"] = not has(t, words.OFF)
    if view:
        result.actions.append({"type": "set_view", **view})
    for preset, choices in (("front", words.FRONT), ("top", words.TOP), ("side", words.SIDE), ("iso", words.ISO), ("fit", words.FIT)):
        if has(t, choices):
            result.actions.append({"type": "camera", "preset": preset})
            break

    kind = None
    for name, choices in (
        ("streamlines", words.STREAMLINES), ("glyphs", words.GLYPHS), ("contour", words.CONTOUR),
        ("slice", words.SLICE), ("threshold", words.THRESHOLD), ("volume", words.VOLUME),
    ):
        if has(t, choices):
            kind = name
            break
    wants_outliers = has(t, words.OUTLIERS)
    variable_mentioned = any(has(t, phrases) for phrases, _ in words.QUANTITIES.values()) or has(t, words.SHOW)
    if kind or wants_outliers or variable_mentioned or (cmap and not style):
        dataset = target_dataset(t, ctx, result)
        if dataset is not None:
            if kind:
                _analysis(kind, t, original, dataset, ctx, result, cmap)
            elif wants_outliers:
                variable = find_variable(t, original, dataset)
                if variable is None and ctx.selected is not None and ctx.selected.data and ctx.selected.data.variable:
                    variable = next((v for v in _variables(dataset) if v["key"] == ctx.selected.data.variable), None)
                variable = variable or next(iter(_variables(dataset)), None)
                if variable is None:
                    result.note("assistant.no_variables", filename=dataset.filename)
                else:
                    result.actions.append(
                        {"type": "outliers", "dataset_id": dataset.id, "variable": variable["key"], "component": "magnitude"}
                    )
            else:
                variable = find_variable(t, original, dataset)
                if variable is None and not cmap:
                    result.note("assistant.choose_variable", variables=[v["name"] for v in _variables(dataset)][:20])
                else:
                    target = _display_target(ctx, dataset)
                    display = {
                        "variable": variable["key"] if variable else None,
                        "component": _component(variable) if variable else None,
                        "color_map": cmap,
                    }
                    if variable is None:
                        display = {"color_map": cmap}
                    if target is not None:
                        result.actions.append({"type": "set_display", "object_id": target.id, **display})
                    else:
                        result.actions.append({"type": "add_dataset", "dataset_id": dataset.id, **display})
    if not result.actions and not result.notes:
        result.note("assistant.not_understood")
    return result
