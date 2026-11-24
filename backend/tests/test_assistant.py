from types import SimpleNamespace

import pytest

from app.assistant.rules import Context, color_map, has, normalize, numbers, plan
from app.assistant.schemas import Plan
from app.projects.scene import Scene


def var(key: str, components: int = 1, low: float = 0.0, high: float = 10.0) -> dict:
    """메타 변수 하나."""
    association, _, name = key.partition(":")
    out = {"key": key, "name": name, "association": association, "components": components, "min": [low] * components, "max": [high] * components}
    if components > 1:
        out["magnitude"] = {"min": low, "max": high}
    return out


def dataset(id_: int = 1, filename: str = "flow.vtu", fmt: str = "vtu", vtk_type: str = "UnstructuredGrid", variables=None):
    """준비된 데이터 하나(DB 없이)."""
    variables = variables if variables is not None else [var("point:U", 3), var("point:p", 1, -5, 5), var("point:T", 1, 290, 310), var("cell:id")]
    return SimpleNamespace(
        id=id_, filename=filename, format=fmt,
        meta={"vtk_type": vtk_type, "bounds": [0, 2, 0, 2, 0, 2], "variables": variables, "time": None},
    )


def run(text: str, datasets=None, scene=None, selected=None):
    """계획 세우기 → 검사한 Plan."""
    scene = scene or Scene()
    result = plan(text, Context(datasets=datasets if datasets is not None else [dataset()], scene=scene, selected=selected))
    return Plan.model_validate({"planner": "rules", "text": text, "actions": result.actions, "notes": result.notes})


def types(p: Plan) -> list[str]:
    """계획의 행동 종류."""
    return [a.type for a in p.actions]


def notes(p: Plan) -> list[str]:
    """안내 코드."""
    return [n.code for n in p.notes]


# 문서 7장의 예시 문장들 (네 언어)
VELOCITY = ["이 데이터의 속도 분포를 시각화해 줘.", "Visualize the velocity distribution of this data.", "把这个数据的速度分布可视化。", "このデータの速度分布を可視化して。"]
PRESSURE = ["압력 분포를 파란색에서 빨간색으로 표현해 줘.", "Show the pressure from blue to red.", "用从蓝色到红色显示压力分布。", "圧力分布を青から赤で表示して。"]
STREAM = ["유동의 흐름을 Streamline으로 보여 줘.", "Show the flow with streamlines.", "用流线显示流动。", "流れを流線で見せて。"]
PAPER = ["논문에 사용할 수 있도록 흰색 배경으로 변경해 줘.", "Change to a white background for a paper.", "改成论文用的白色背景。", "論文用に白い背景にして。"]
RENDER = ["이 장면을 4K 영상으로 렌더링해 줘.", "Render this scene as a 4K video.", "把这个场景渲染成4K视频。", "このシーンを4K動画でレンダリングして。"]
OUTLIER = ["데이터의 이상값을 확인해 줘.", "Check the data for outliers.", "检查数据的异常值。", "データの外れ値を確認して。"]
ANIMATE = ["시간에 따른 입자 움직임을 애니메이션으로 만들어 줘.", "Animate the particle motion over time.", "制作粒子随时间运动的动画。", "時間に沿った粒子の動きをアニメーションにして。"]


@pytest.mark.parametrize("text", VELOCITY)
def test_velocity_shown_by_magnitude(text):
    p = run(text)
    assert types(p) == ["add_dataset"]
    assert (p.actions[0].variable, p.actions[0].component) == ("point:U", "magnitude")


@pytest.mark.parametrize("text", PRESSURE)
def test_pressure_blue_to_red(text):
    p = run(text)
    assert types(p) == ["add_dataset"]
    assert (p.actions[0].variable, p.actions[0].color_map) == ("point:p", "coolwarm")


@pytest.mark.parametrize("text", STREAM)
def test_streamlines(text):
    p = run(text)
    assert types(p) == ["add_analysis"]
    params = p.actions[0].params
    assert (params.kind, params.vector, params.seed.kind) == ("streamlines", "point:U", "sphere")


@pytest.mark.parametrize("text", PAPER)
def test_paper_white_background(text):
    p = run(text)
    assert types(p) == ["style", "set_view"]
    assert p.actions[0].name == "paper"
    assert p.actions[1].background == "#ffffff"


@pytest.mark.parametrize("text", RENDER)
def test_render_is_honestly_unsupported(text):
    p = run(text)
    assert p.actions == []
    assert {"code": "assistant.unsupported", "params": {"feature": "render", "phase": 4}} in [n.model_dump() for n in p.notes]


@pytest.mark.parametrize("text", OUTLIER)
def test_outliers(text):
    p = run(text)
    assert types(p) == ["outliers"]


@pytest.mark.parametrize("text", ANIMATE)
def test_animation_unsupported_with_time_hint(text):
    p = run(text)
    assert "assistant.unsupported" in notes(p)
    assert "assistant.time_hint" in notes(p)
    assert p.actions == []


def test_existing_object_is_changed_not_duplicated():
    scene = Scene.model_validate({"objects": [{"id": "d1", "name": "Flow", "type": "dataset", "data": {"dataset_id": 1}}]})
    p = run("show pressure", scene=scene)
    assert types(p) == ["set_display"]
    assert p.actions[0].object_id == "d1"


def test_selected_object_decides_dataset():
    a, b = dataset(1, "a.vtu"), dataset(2, "b.vtu")
    scene = Scene.model_validate({"objects": [{"id": "d2", "name": "B", "type": "dataset", "data": {"dataset_id": 2}}]})
    p = run("show pressure", datasets=[a, b], scene=scene, selected=scene.objects[0])
    assert p.actions[0].object_id == "d2"


def test_several_datasets_ask_which():
    p = run("show pressure", datasets=[dataset(1, "a.vtu"), dataset(2, "b.vtu")])
    assert p.actions == []
    assert notes(p) == ["assistant.choose_dataset"]
    assert p.notes[0].params["files"] == ["a.vtu", "b.vtu"]


def test_filename_in_text_picks_dataset():
    p = run("show pressure of b.vtu", datasets=[dataset(1, "a.vtu"), dataset(2, "b.vtu")])
    assert p.actions[0].dataset_id == 2


def test_no_dataset():
    assert notes(run("show pressure", datasets=[])) == ["assistant.no_dataset"]


def test_explicit_variable_name():
    p = run("color by T")
    assert p.actions[0].variable == "point:T"


def test_unknown_variable_asks():
    p = run("show the salinity")
    assert notes(p) == ["assistant.choose_variable"]


@pytest.mark.parametrize(
    "text, low, high",
    [
        ("threshold p above 2", 2, 5),
        ("p 2 이상만 threshold", 2, 5),
        ("threshold p below -1", -5, -1),
        ("threshold p between 1 and 3", 1, 3),
        ("压力阈值 1 到 3", 1, 3),
    ],
)
def test_threshold_bounds(text, low, high):
    params = run(text).actions[0].params
    assert (params.lower, params.upper) == (low, high)


def test_contour_numbers():
    params = run("isosurface of p at 0.5 and 1.5").actions[0].params
    assert (params.kind, params.variable, params.values) == ("contour", "point:p", [0.5, 1.5])


def test_contour_default_middle():
    params = run("등값면 만들어 줘").actions[0].params
    assert params.kind == "contour"
    assert params.values == [5.0]


@pytest.mark.parametrize("text, normal, position", [("slice along z at 0.25", [0, 0, 1], 0.25), ("x 단면", [1, 0, 0], 1.0)])
def test_slice(text, normal, position):
    params = run(text).actions[0].params
    assert params.normal == normal
    assert params.origin[normal.index(1)] == position


def test_glyphs():
    params = run("화살표로 벡터장 보여 줘").actions[0].params
    assert (params.kind, params.vector) == ("glyphs", "point:U")


def test_volume_needs_image_data():
    p = run("volume render the pressure")
    assert notes(p) == ["assistant.volume_needs_image"]
    image = dataset(fmt="vti", vtk_type="ImageData")
    assert run("volume render the pressure", datasets=[image]).actions[0].params.kind == "volume"


def test_analysis_needs_vtk():
    csv = dataset(fmt="csv", vtk_type=None)
    assert notes(run("streamlines please", datasets=[csv])) == ["assistant.needs_vtk"]


def test_streamlines_need_vector():
    scalar_only = dataset(variables=[var("point:p")])
    assert notes(run("show streamlines", datasets=[scalar_only])) == ["assistant.needs_vector"]


@pytest.mark.parametrize(
    "text, view",
    [
        ("hide the grid", {"grid": False}),
        ("그리드 꺼 줘", {"grid": False}),
        ("show grid", {"grid": True}),
        ("dark background", {"background": "#0d1117"}),
        ("黒い背景にして", {"background": "#0d1117"}),
    ],
)
def test_view(text, view):
    p = run(text)
    assert p.actions[0].model_dump(exclude_none=True) == {"type": "set_view", **view}


@pytest.mark.parametrize("text, preset", [("front view", "front"), ("위에서 보기", "top"), ("等轴视图", "iso"), ("fit all", "fit")])
def test_camera(text, preset):
    assert run(text).actions[0].preset == preset


def test_presentation_style():
    assert run("발표용 스타일로").actions[0].name == "presentation"


def test_help_and_not_understood():
    assert notes(run("help")) == ["assistant.help"]
    assert notes(run("bonjour")) == ["assistant.not_understood"]


def test_vorticity_not_faked():
    assert "assistant.not_implemented" in notes(run("show vorticity"))


def test_helpers():
    assert numbers("render at 4k with 0.5 and -2e3") == [0.5, -2000.0]
    assert has(normalize("CONTOUR"), ("contour",))
    assert not has("contour", ("on",))
    assert color_map("viridis please") == "viridis"
    assert color_map("흑백으로") == "grayscale"
    assert color_map("blue") is None
