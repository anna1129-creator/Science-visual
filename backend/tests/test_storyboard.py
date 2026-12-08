"""줄거리 → 장면: 예시 두 개(헬리코이드 과정 · 입자 나선), 순서 검사, 새 프로젝트 만들기, AI 줄거리 검사."""

import copy

import pytest
from helpers import make_project  # noqa: F401  (픽스처 모듈 읽기)

from app.papers import extract as paper_extract
from app.projects.scene import Scene
from app.storyboard import build
from app.storyboard.examples import EXAMPLES
from app.storyboard.schema import PALETTES, Storyboard, palette_of


def _build(raw: dict):
    return build.build(Storyboard.model_validate(raw))


def test_examples_make_valid_scenes():
    for key, raw in EXAMPLES.items():
        scene, warnings = _build(raw)
        Scene.model_validate(scene)
        assert warnings == [], key
        assert scene["animation"]["duration"] == pytest.approx(sum(s["duration"] for s in raw["shots"]))
        titles = [c["title"] for c in scene["animation"]["captions"]]
        assert raw["title"] in titles and all(s["title"] in titles for s in raw["shots"])


def test_mould_process_keys():
    scene, _ = _build(EXAMPLES["ha2024_silica_mould"])
    tracks = {t["object_id"]: t for t in scene["animation"]["tracks"]}
    assert set(tracks) == {"subject", "shell", "fill1", "cmp7_1", "cmp7_2", "cmp7_3"}
    au = tracks["subject"]["grow"]
    assert au[0]["radius"] > 150 and au[-1]["radius"] == 18  # 바깥부터 깎여 씨앗(18 nm)
    ag = tracks["fill1"]["grow"]
    assert ag[0]["radius"] == 18 and ag[-1]["radius"] > 150  # 씨앗에서 주형을 채움
    assert ag[0]["time"] >= au[-1]["time"]  # 녹인 뒤에 자람
    shell = next(o for o in scene["objects"] if o["id"] == "shell")["shape"]["chiral"]
    assert shell["core"] == "hollow" and shell["shell_shape"] == "rounded" and shell["shell_thickness"] == 50
    subject = next(o for o in scene["objects"] if o["id"] == "subject")["shape"]["chiral"]
    assert subject["edge"] == 190 and subject["gap_width"] == 20
    metals = [next(o for o in scene["objects"] if o["id"] == f"cmp7_{k}")["shape"]["chiral"]["material"] for k in (1, 2, 3)]
    assert metals == ["Pd", "Ag", "Pt"]


def test_same_storyboard_same_scene():
    assert _build(EXAMPLES["kuzyk2012_helix"]) == _build(EXAMPLES["kuzyk2012_helix"])


def test_handedness_compare_is_a_mirror_pair():
    scene, _ = _build(EXAMPLES["kuzyk2012_helix"])
    pair = [o for o in scene["objects"] if o["id"].startswith("cmp")]
    assert sorted(o["shape"]["chiral"]["handedness"] for o in pair) == ["left", "right"]
    assert pair[0]["transform"]["position"][0] == -pair[1]["transform"]["position"][0]


@pytest.mark.parametrize("change, code", [
    (lambda sb: sb["shots"].insert(1, {"kind": "grow_fill", "metal": "Ag", "title": "too early"}), "storyboard_shot_order"),
    (lambda sb: sb["shots"].__setitem__(4, {**sb["shots"][4], "metal": None}), "storyboard_shot_needs_metal"),
    (lambda sb: sb["subject"].update(model="particle_helix", params=[]), "storyboard_shot_unsupported"),
])
def test_bad_order_or_unsupported_shots(change, code):
    raw = copy.deepcopy(EXAMPLES["ha2024_silica_mould"])
    change(raw)
    with pytest.raises(build.StoryboardError) as exc:
        _build(raw)
    assert exc.value.code == code


def test_unknown_param_is_reported_not_used():
    raw = copy.deepcopy(EXAMPLES["kuzyk2012_helix"])
    raw["subject"]["params"].append({"name": "edge", "value": 5})
    _, warnings = _build(raw)
    assert warnings == [{"code": "storyboard_param_ignored", "params": {"name": "edge"}}]


@pytest.mark.asyncio
async def test_api_examples_preview_and_new_project(client):
    examples = (await client.get("/storyboard/examples")).json()
    assert {e["id"] for e in examples} == set(EXAMPLES)
    board = next(e["storyboard"] for e in examples if e["id"] == "kuzyk2012_helix")
    preview = (await client.post("/storyboard/preview", json={"storyboard": board})).json()
    assert preview["duration"] == 9 and preview["objects"] == 3
    before = len((await client.get("/projects")).json())
    res = await client.post("/storyboard/project", json={"storyboard": board})
    assert res.status_code == 201, res.text
    project = (await client.get(f"/projects/{res.json()['project_id']}")).json()
    assert project["name"] == board["title"] and len(project["scene"]["animation"]["captions"]) == len(board["shots"]) + 2
    assert len((await client.get("/projects")).json()) == before + 1
    bad = copy.deepcopy(board)
    bad["shots"].insert(0, {"kind": "coat", "duration": 2, "title": "x"})
    err = await client.post("/storyboard/project", json={"storyboard": bad})
    assert err.status_code == 422 and err.json()["detail"]["code"] == "storyboard_shot_unsupported"


def test_ai_storyboard_is_cleaned_and_quotes_checked():
    raw = copy.deepcopy(EXAMPLES["kuzyk2012_helix"])
    raw["shots"][0]["duration"] = 99  # 너무 김 → 30 으로
    raw["shots"][0]["title"] = ""     # 빈 제목 → 종류 이름
    for shot in raw["shots"]:
        shot.setdefault("metal", None)
        shot.setdefault("metals", [])
        shot.setdefault("amount", None)
        shot.setdefault("page", None)
        shot.setdefault("quote", "")
    pages = ["", "Left- and right-handed nanohelices (diameter 34 nm, helical pitch 57 nm) are formed by nine gold nanoparticles each of "
                 "diameter 10 nm that are attached to the surface of DNA origami 24-helix bundles (each of diameter 16 nm)."]
    for param in raw["subject"]["params"]:
        param["page"] = 2
    board, error, checks = paper_extract.check_storyboard(raw, pages)
    assert error is None and board["shots"][0]["duration"] == 30 and board["shots"][0]["title"] == "intro"
    assert all(c["verified"] and c["verified_page"] == 2 for c in checks)
    assert paper_extract.check_storyboard(None, pages)[1] == "storyboard_missing"
    broken = copy.deepcopy(raw)
    broken["subject"]["model"] = "spaceship"
    assert paper_extract.check_storyboard(broken, pages)[0] is None


@pytest.mark.asyncio
async def test_fill_empty_project_keeps_publication_and_refuses_full_one(client):
    from helpers import make_project as make

    board = Storyboard.model_validate(EXAMPLES["kuzyk2012_helix"]).model_dump()
    project = await make(client, "From PDF")
    current = (await client.get(f"/projects/{project['id']}")).json()
    scene = current["scene"]
    scene["publication"] = {"venue": "acs", "custom": None, "approvals": []}
    await client.put(f"/projects/{project['id']}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    res = await client.post("/storyboard/project", json={"storyboard": board, "project_id": project["id"]})
    assert res.status_code == 201 and res.json()["project_id"] == project["id"]
    filled = (await client.get(f"/projects/{project['id']}")).json()
    assert filled["scene"]["publication"]["venue"] == "acs" and len(filled["scene"]["objects"]) == 3
    again = await client.post("/storyboard/project", json={"storyboard": board, "project_id": project["id"]})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "storyboard_project_not_empty"


def test_spline_camera_passes_keys_without_stopping():
    """곡선 보간: 키 위치는 그대로 지나고, 가운데 키에서 속도가 0 이 아니다(smooth 는 키마다 멈춤). 처음 · 끝은 천천히."""
    from app.render import timeline

    keys = [{"time": 0.0, "position": [0.0, 0, 0], "target": [0, 0, 0], "fov": 30},
            {"time": 2.0, "position": [10.0, 0, 0], "target": [0, 0, 0], "fov": 30},
            {"time": 4.0, "position": [20.0, 0, 0], "target": [0, 0, 0], "fov": 30}]
    spline = {"camera": keys, "interpolation": "spline"}
    smooth = {"camera": keys, "interpolation": "smooth"}
    x = lambda anim, t: timeline.camera_at(anim, t, None)["position"][0]  # noqa: E731
    assert x(spline, 2.0) == pytest.approx(10.0) and x(spline, 0.0) == 0 and x(spline, 4.0) == 20
    speed = lambda anim, t, h=1e-3: (x(anim, t + h) - x(anim, t - h)) / (2 * h)  # noqa: E731
    assert speed(smooth, 2.0) == pytest.approx(0.0, abs=1e-2)
    assert speed(spline, 2.0) == pytest.approx(5.0, rel=1e-3)  # 이어서 지나감
    assert speed(spline, 1e-3) < 1.0  # 처음은 천천히


@pytest.mark.asyncio
async def test_render_segment_starts_later(client, app, tmp_path):
    """부분 렌더: start 부터 duration 만큼만 프레임을 만든다(장면 하나 다시 렌더)."""
    import dataclasses
    import json
    import zipfile

    from helpers import make_project as make

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    board = Storyboard.model_validate(EXAMPLES["kuzyk2012_helix"]).model_dump()
    made = (await client.post("/storyboard/project", json={"storyboard": board})).json()
    res = await client.post(f"/projects/{made['project_id']}/renders", json={"settings": {
        "target": "cloud_package", "output": "png", "fps": 4, "start": 4.0, "duration": 1.0}})
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "ready", render
    archive = tmp_path / "s.zip"
    archive.write_bytes((await client.get(f"/renders/{render['id']}/files/cloud_package.zip")).content)
    pkg = json.loads(zipfile.ZipFile(archive).read("svs_cloud/package/package.json"))
    assert [f["time"] for f in pkg["frames"]] == [4.0, 4.25, 4.5, 4.75]
    late = await client.post(f"/projects/{made['project_id']}/renders", json={"settings": {"target": "cloud_package", "output": "png", "start": 99}})
    await app.state.runner.drain()
    failed = (await client.get(f"/renders/{late.json()['render']['id']}")).json()
    assert failed["status"] == "failed" and failed["error"]["code"] == "render_start_beyond_end"


@pytest.mark.parametrize("style, look, effect", [("structure", "studio", "scale_bar"), ("scientific", "bright", "scale_bar"),
                                                  ("cinematic", None, "fade_cuts")])
def test_video_directions(style, look, effect):
    raw = copy.deepcopy(EXAMPLES["ha2024_silica_mould"])
    raw["style"] = style
    scene, _ = _build(raw)
    Scene.model_validate(scene)
    anim = scene["animation"]
    assert scene["view"]["look"] == (look or palette_of(Storyboard.model_validate(raw))) and anim["effects"][effect] is True
    if style == "cinematic":  # 12/8: 다큐 배경 틀(제목으로 정함) · 먼지 · 빛 훑기 없음
        assert scene["view"]["look"] in PALETTES and not anim["effects"].get("dust") and not anim["effects"].get("light_sweep")
    assert anim["cuts"] == [3.0, 6.0, 8.0, 11.5, 15.5, 18.0]
    cam = anim["camera"]
    if style == "structure":  # 한 바퀴: 처음과 끝 방향이 같다(360°, 거리는 장면마다 다를 수 있음)
        import math

        heading = [math.atan2(c["position"][0] - c["target"][0], c["position"][2]) for c in (cam[0], cam[-1])]
        assert heading[0] == pytest.approx(heading[1], abs=1e-6)
    if style == "scientific":  # 장면마다 시점 둘(시작 · 끝), 장면 안에서는 다가가기만
        assert len(cam) == 2 * len(raw["shots"])
    if style == "cinematic":  # 처음은 높은 곳에서
        assert cam[0]["position"][1] > cam[1]["position"][1]



@pytest.mark.asyncio
async def test_direction_opens_matching_studio(client):
    """① 분자 · 나노구조 3D → 분자 시각화, ② 과학 시각화 → 데이터 시각화, ③ 시네마틱 → 3D 애니메이션."""
    import copy

    for style, mode in (("structure", "molecular"), ("scientific", "dataviz"), ("cinematic", "animation")):
        sb = copy.deepcopy(EXAMPLES["ha2024_silica_mould"])
        sb["style"] = style
        made = (await client.post("/storyboard/project", json={"storyboard": sb})).json()
        project = (await client.get(f"/projects/{made['project_id']}")).json()
        assert project["mode"] == mode and project["scene"]["mode"] == mode


def _general_board():
    raw = copy.deepcopy(EXAMPLES["ha2024_silica_mould"])
    raw["style"] = "scientific"
    raw["shots"] = [raw["shots"][0],
                    {"kind": "grow_stages", "duration": 6, "title": "Growth", "stages": [{"shape": "sphere", "size": 3}, {"shape": "octahedron", "size": 38},
                                                                                       {"shape": "final", "size": 85}]},
                    {"kind": "size_series", "duration": 5, "title": "Sizes", "sizes": [180, 115, 85]},
                    {"kind": "compare_variants", "duration": 4, "title": "L vs D",
                     "variants": [{"label": "L-GSH", "handedness": "left"}, {"label": "D-GSH", "handedness": "right"}]}]
    return raw


def test_general_shots_any_paper_can_use():
    """세 일반 장면: 단계마다 모양 · 크기가 바뀌고 카메라가 그 크기로 다시 담음, 크기 비교는 실제 비율, 조건 비교는 손잡이만 바뀜."""
    import math

    raw = _general_board()
    scene, _ = _build(raw)
    Scene.model_validate(scene)
    objs = {o["id"]: o for o in scene["objects"]}
    assert objs["stage2_1"]["shape"]["chiral"] == {**objs["stage2_1"]["shape"]["chiral"], "model": "nanocrystal", "shape": "sphere", "size": 3}
    assert objs["stage2_2"]["shape"]["chiral"]["shape"] == "octahedron" and objs["stage2_3"]["shape"]["chiral"]["model"] == "helicoid"
    cam = scene["animation"]["camera"]
    dist = {k["time"]: math.dist(k["position"], k["target"]) for k in cam}
    s0 = float(raw["shots"][0]["duration"])
    assert dist[s0] < dist[s0 + 2] < dist[s0 + 4]  # 3 nm → 38 nm → 85 nm: 카메라가 단계마다 물러남(축척 막대가 실제 크기)
    tracks = {tr["object_id"]: tr for tr in scene["animation"]["tracks"]}
    scales = [tracks[f"size3_{k}"]["transform"][0]["scale"][0] for k in (1, 2, 3)]
    assert scales[0] / scales[2] == pytest.approx(180 / 85)  # 실제 크기 비율
    hands = [objs[f"var4_{k}"]["shape"]["chiral"]["handedness"] for k in (1, 2)]
    assert hands == ["left", "right"] and objs["var4_1"]["name"] == "L-GSH"
    for oid in ("subject", "stage2_3", "size3_1"):  # 앞 장면 물체는 다음 장면에서 사라짐
        last = tracks[oid]["transform"][-1]
        assert last["visible"] is False and last["time"] < s0 + 11.5


def test_general_shots_need_enough_items():
    raw = _general_board()
    raw["shots"][2]["sizes"] = [180]
    with pytest.raises(build.StoryboardError) as err:
        build.build(Storyboard.model_validate(raw))
    assert err.value.code == "storyboard_shot_needs_sizes"
