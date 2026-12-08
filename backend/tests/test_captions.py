"""자막 · 제목: 장면 검사, 시각별 불투명도, 그림에 얹기, 클라우드 작업에서 두 번 얹지 않기, 과정 애니메이션 장면 범위."""

import dataclasses
import json

import numpy as np
import pytest
from helpers import make_project
from PIL import Image

from app.projects.scene import Scene
from app.render import captions, package, svs_worker

CAMERA = {"position": [0, 60, 600], "target": [0, 0, 0], "fov": 35}


def _scene(captions_list, duration=10.0):
    return {"objects": [], "animation": {"duration": duration, "captions": captions_list}}


def test_caption_schema():
    ok = Scene.model_validate(_scene([{"start": 1, "end": 3, "title": "Au etching"}]))
    assert ok.animation.captions[0].place == "lower_left" and ok.animation.captions[0].subtitle == ""
    for bad in ({"start": 3, "end": 3, "title": "x"}, {"start": 1, "end": 2, "title": ""}, {"start": 12, "end": 13, "title": "late"}):
        with pytest.raises(ValueError):
            Scene.model_validate(_scene([bad]))


def test_fade_in_and_out():
    c = [{"start": 1.0, "end": 3.0, "title": "A"}, {"start": 2.0, "end": 2.2, "title": "short"}]
    assert captions.active(c, 0.99) == []
    assert captions.active(c, 1.0)[0]["alpha"] == 0
    assert captions.active(c, 1.2)[0]["alpha"] == pytest.approx(0.5)
    assert captions.active(c, 2.0)[0]["alpha"] == 1
    assert captions.active(c, 3.0) == []
    short = [x for x in captions.active(c, 2.1) if x["title"] == "short"][0]
    assert short["alpha"] == pytest.approx(1.0)  # 짧은 자막은 길이의 반 동안 나타남


def test_burn_draws_text_and_keeps_size(tmp_path):
    path = tmp_path / "frame_00000.png"
    Image.new("RGB", (320, 180), (5, 8, 14)).save(path)
    captions.burn(path, [{"title": "Au 에칭", "subtitle": "희석 왕수 30분", "place": "lower_left", "alpha": 1.0}])
    after = np.asarray(Image.open(path).convert("RGB"), np.float64)
    assert after.shape == (180, 320, 3)
    assert after[90:, :160].max() > 150  # 왼쪽 아래에 밝은 글자
    assert after[:60, 200:].max() < 20  # 다른 곳은 그대로


def test_burn_keeps_transparency(tmp_path):
    path = tmp_path / "frame_00000.png"
    Image.new("RGBA", (200, 120), (0, 0, 0, 0)).save(path)
    captions.burn(path, [{"title": "T", "subtitle": "", "place": "upper_left", "alpha": 1.0}])
    out = Image.open(path)
    assert out.mode == "RGBA"
    alpha = np.asarray(out)[..., 3]
    assert alpha.max() > 0 and alpha[-10:, -10:].max() == 0


def test_worker_does_not_burn_twice(tmp_path):
    frames = [{"captions": [{"title": "A", "subtitle": "", "place": "lower_left", "alpha": 1.0}]}, {"captions": []}]
    Image.new("RGB", (160, 90), (0, 0, 0)).save(tmp_path / "frame_00000.png")
    Image.new("RGB", (160, 90), (0, 0, 0)).save(tmp_path / "frame_00001.png")
    first = svs_worker.burn_captions(tmp_path, frames)
    once = np.asarray(Image.open(tmp_path / "frame_00000.png")).copy()
    second = svs_worker.burn_captions(tmp_path, frames)
    assert first["burned"] == 1 and second["burned"] == 0
    assert np.array_equal(once, np.asarray(Image.open(tmp_path / "frame_00000.png")))
    assert json.loads((tmp_path / svs_worker.CAPTIONED).read_text()) == [0]
    assert np.asarray(Image.open(tmp_path / "frame_00001.png")).max() == 0


def test_scene_bounds_cover_objects_that_appear_later():
    local = {"a": (np.array([-1.0, -1, -1]), np.array([1.0, 1, 1])), "b": (np.array([-1.0, -1, -1]), np.array([1.0, 1, 1]))}
    hidden_b = {"a": {"position": [0, 0, 0], "scale": [1, 1, 1], "visible": True}, "b": {"position": [10, 0, 0], "scale": [1, 1, 1], "visible": False}}
    shown_b = {**hidden_b, "b": {**hidden_b["b"], "visible": True}}
    first_only = package._scene_bounds(local, [hidden_b])
    whole = package._scene_bounds(local, [hidden_b, shown_b])
    assert first_only["max"][0] < 3 and whole["max"][0] > 10


@pytest.mark.asyncio
async def test_package_frames_carry_captions(client, app, tmp_path):
    import zipfile

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    project = await make_project(client, "Captions")
    box = {"id": "b", "name": "b", "type": "geometry", "shape": {"kind": "box", "size": [1, 1, 1]}}
    scene = {"objects": [box], "camera": CAMERA,
             "animation": {"duration": 2.0, "fps": 4, "captions": [{"start": 0.5, "end": 1.5, "title": "Step 1", "subtitle": "src"}]}}
    current = (await client.get(f"/projects/{project['id']}")).json()
    res = await client.put(f"/projects/{project['id']}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert res.status_code == 200, res.text
    for on in (True, False):
        res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"target": "cloud_package", "output": "png", "captions": on}})
        await app.state.runner.drain()
        render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
        assert render["status"] == "ready", render
        archive = tmp_path / f"p{on}.zip"
        archive.write_bytes((await client.get(f"/renders/{render['id']}/files/cloud_package.zip")).content)
        zf = zipfile.ZipFile(archive)
        pkg = json.loads(zf.read("svs_cloud/package/package.json"))
        shown = [bool(f["captions"]) for f in pkg["frames"]]
        if on:
            assert shown == [False, False, True, True, True, True, False, False]
            assert render["report"]["captions"]["count"] == 1
            assert "svs_cloud/captions.py" in zf.namelist()
        else:
            assert not any(shown) and render["report"]["captions"] is None


def test_scale_bar_and_fade_overlay(tmp_path):
    from app.render import captions as cap

    assert cap.scale_length(2.0, 1000) == 50  # 화면 폭 12 % ≈ 60 nm → 가까운 깔끔한 값 50
    assert cap.scale_length(0.2, 1000) == 500
    path = tmp_path / "frame_00000.png"
    Image.new("RGB", (400, 225), (200, 200, 200)).save(path)
    cap.burn(path, [], {"fade": 1.0, "px_per_nm": None})
    assert np.asarray(Image.open(path)).max() < 3  # 완전히 검게
    Image.new("RGB", (400, 225), (0, 0, 0)).save(path)
    cap.burn(path, [], {"fade": 0.0, "px_per_nm": 2.0})
    img = np.asarray(Image.open(path).convert("RGB"), np.float64)
    assert img[150:, 250:].max() > 200 and img[:100, :200].max() == 0  # 오른쪽 아래에만 막대 · 글자
    assert cap.needs_burn({"overlay": {"px_per_nm": 1.0}}) and not cap.needs_burn({"captions": [], "overlay": {"fade": 0}})


def test_overlay_values_from_cuts_and_camera():
    from app.render import package

    anim = {"cuts": [2.0]}
    cam = {"position": [0, 0, 100.0], "target": [0, 0, 0], "fov": 90.0}
    on = {"fade_cuts": True, "fade_seconds": 0.5, "scale_bar": True}
    near = package._overlay({"time": 2.0, "camera": cam}, anim, on, 200)
    half = package._overlay({"time": 2.25, "camera": cam}, anim, on, 200)
    far = package._overlay({"time": 3.0, "camera": cam}, anim, on, 200)
    assert near["fade"] == 1.0 and half["fade"] == pytest.approx(0.5) and far["fade"] == 0.0
    assert near["px_per_nm"] == pytest.approx(200 / (2 * 100 * 1.0))  # 화면 높이 = 2·거리·tan(45°) = 200 nm
    assert package._overlay({"time": 2.0, "camera": cam}, anim, {}, 200) == {"fade": 0.0, "px_per_nm": None}


def test_long_subtitle_wraps_inside_frame(tmp_path):
    """긴 둘째 줄은 화면 폭 안에서 줄을 나눈다(오른쪽이 잘리지 않음)."""
    from PIL import ImageDraw

    font = captions._font("regular", 26)
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    text = "Helicoid geometry parameters are estimated from the CTAB 400 nM (R)-LipoCYS tomography rendering " * 2
    lines = captions.wrap(draw, text.strip(), font, 600)
    assert len(lines) > 1
    assert all(draw.textbbox((0, 0), line, font=font)[2] <= 600 for line in lines)
    assert " ".join(lines) == text.strip()
    path = tmp_path / "frame_00000.png"
    Image.new("RGB", (640, 360), (0, 0, 0)).save(path)
    captions.burn(path, [{"title": "Schematic", "subtitle": text, "place": "upper_left", "alpha": 1.0}])
    after = np.asarray(Image.open(path).convert("RGB"))
    assert after[:, -10:].max() < 20  # 오른쪽 가장자리까지 글자가 넘치지 않음


def test_font_falls_back_to_matplotlib_dejavu(monkeypatch):
    """시스템 글꼴이 없는 곳(Colab 등)에서도 ≥ 가 있는 DejaVu 를 쓴다."""
    monkeypatch.setattr(captions, "FONT_CANDIDATES", {"regular": [], "bold": []})
    assert captions.find_font("regular").endswith("DejaVuSans.ttf")
    assert captions.find_font("bold").endswith("DejaVuSans-Bold.ttf")
    from fontTools.ttLib import TTFont

    assert 0x2265 in TTFont(captions.find_font("regular")).getBestCmap()
