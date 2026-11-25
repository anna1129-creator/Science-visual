"""측정 금속 광학 상수 · 실리카 껍질 · 영화 같은 연출(데이터 색 지도와는 함께 못 씀) · 실제 Blender 렌더."""

import dataclasses
import json
import re
from pathlib import Path

import numpy as np
import pytest
from helpers import make_project

from app.chiral import builders as b
from app.chiral import optics
from app.chiral import schemas as s
from app.config import find_blender

BLENDER = find_blender()
needs_blender = pytest.mark.skipif(BLENDER is None, reason="Blender not installed (tools/blender-*)")
FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src"
CAMERA = {"position": [0, 60, 600], "target": [0, 0, 0], "fov": 35}


def test_measured_optical_constants():
    """Johnson & Christy 금: 650 nm 에서 n ≈ 0.16, k ≈ 3.6(문헌 표 값), 은은 가시광 반사율 0.97 이상."""
    n, k = optics.nk("Au", 650)
    assert n == pytest.approx(0.156, abs=0.01) and k == pytest.approx(3.60, abs=0.05)
    assert min(optics.conductor("Ag")["reflectance"]) > 0.97
    au = optics.conductor("Au")["reflectance"]
    assert au[0] > au[1] > au[2]  # 금은 빨강을 가장 잘 반사(노란색)
    for metal in optics.FILES:
        c = optics.conductor(metal)
        assert all(0 < r < 1 for r in c["reflectance"]) and c["source"]
    with pytest.raises(ValueError):
        optics.nk("Au", 5000)


def test_viewport_metal_colours_match_measured_reflectance():
    text = (FRONT / "features/editor/chirality/structures/catalog.ts").read_text(encoding="utf-8")
    found = dict(re.findall(r'(Au|Ag|Pd|Pt): \{ base_color: "(#[0-9a-f]{6})"', text))
    assert found == {m: optics.conductor(m)["srgb"] for m in ("Au", "Ag", "Pd", "Pt")}


def test_helicoid_silica_shell_wraps_the_particle():
    bare = b.build(s.Helicoid(resolution=48))
    shelled = b.build(s.Helicoid(resolution=48, shell_thickness=20))
    roles = [p[0] for p in shelled.parts]
    assert roles == ["main", "glass"]
    body = shelled.parts[0][1]
    shell = shelled.parts[1][1]
    assert shell.max(axis=0)[0] - shell.min(axis=0)[0] > body.max(axis=0)[0] - body.min(axis=0)[0] + 30
    assert [p[0] for p in bare.parts] == ["main"]


async def _scene(client, project_id: int, scene: dict) -> None:
    current = (await client.get(f"/projects/{project_id}")).json()
    res = await client.put(f"/projects/{project_id}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert res.status_code == 200, res.text


def _helicoid(oid: str, metal: str, x: float, shell: float = 0) -> dict:
    return {"id": oid, "name": oid, "type": "geometry", "transform": {"position": [x, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]},
            "shape": {"kind": "chiral", "chiral": {"model": "helicoid", "material": metal, "resolution": 32, "shell_thickness": shell}}}


@pytest.mark.asyncio
async def test_package_uses_measured_metal_and_glass(client, app, tmp_path):
    import zipfile

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    project = await make_project(client, "Look package")
    await _scene(client, project["id"], {"objects": [_helicoid("au", "Au", -120, shell=20), _helicoid("pt", "Pt", 120)], "camera": CAMERA})
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"target": "cloud_package", "look": "cinematic",
                                                                                   "output": "png", "still": True}})
    assert res.status_code == 202
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "ready", render
    report = render["report"]
    assert report["look"]["name"] == "cinematic" and "out-of-focus light dots" in report["look"]["decorative"]
    assert {m["metal"] for m in report["materials"]} == {"Au", "Pt"}
    data = (await client.get(f"/renders/{render['id']}/files/cloud_package.zip")).content
    archive = tmp_path / "p.zip"
    archive.write_bytes(data)
    pkg = json.loads(zipfile.ZipFile(archive).read("svs_cloud/package/package.json"))
    kinds = {(p["object"], p["role"]): p["material"]["kind"] for p in pkg["pieces"]}
    assert kinds == {("au", "main"): "metal", ("au", "glass"): "glass", ("pt", "main"): "metal"}
    au = next(p for p in pkg["pieces"] if p["object"] == "au" and p["role"] == "main")
    assert au["material"]["n"] == optics.conductor("Au")["n"]
    assert pkg["bounds"]["radius"] > 100


@pytest.mark.asyncio
async def test_cinematic_look_refused_with_data_colour_maps(client, app):
    from helpers import ready

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    project = await make_project(client, "Look data")
    points = await ready(client, app, project["id"], "p.csv", b"x,y,z,f\n0,0,0,1\n1,0,0,2\n0,1,0,3\n")
    obj = {"id": "pts", "name": "pts", "type": "dataset", "data": {"dataset_id": points["id"], "variable": "point:f"}}
    await _scene(client, project["id"], {"objects": [obj], "camera": CAMERA})
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"target": "cloud_package", "look": "cinematic",
                                                                                   "output": "png", "still": True}})
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "failed" and render["error"]["code"] == "render_look_data_colors"


@needs_blender
@pytest.mark.asyncio
async def test_real_cinematic_render(client, app):
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=BLENDER)
    project = await make_project(client, "Look real")
    await _scene(client, project["id"], {"objects": [_helicoid("ag", "Ag", 0, shell=15)], "camera": CAMERA})
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"look": "cinematic", "resolution": "custom",
                                                                                   "width": 96, "height": 54, "output": "png",
                                                                                   "still": True, "samples": 2}})
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "ready", render
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO((await client.get(f"/renders/{render['id']}/files/image.png")).content)).convert("RGB")
    pixels = np.asarray(image, np.float64)
    assert pixels[..., 2].mean() > pixels[..., 0].mean()  # 푸른 배경 · 윤곽광


def test_hollow_mould_is_shell_with_particle_shaped_cavity():
    """빈 주형: 금속 조각 없이 유리 하나. 안쪽 면은 입자 면 그대로(법선은 빈 속을 향함)라 유리 부피 = 껍질 부피 − 입자 부피."""
    filled = b.build(s.Helicoid(resolution=40, shell_thickness=20))
    hollow = b.build(s.Helicoid(resolution=40, shell_thickness=20, core="hollow"))
    assert [p[0] for p in hollow.parts] == ["glass"]

    def volume(verts, faces):
        v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
        return float(np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum() / 6)

    body = volume(*filled.parts[0][1:])
    outer = volume(*filled.parts[1][1:])
    glass = volume(*hollow.parts[0][1:])
    assert glass == pytest.approx(outer - body, rel=1e-6)
    assert 0 < glass < outer
    no_shell = b.build(s.Helicoid(resolution=24, core="hollow"))
    assert any(i["code"] == "chiral_hollow_needs_shell" and i["level"] == "error" for i in no_shell.issues)


@pytest.mark.asyncio
async def test_plain_shape_can_use_measured_metal(client, app, tmp_path):
    """씨앗 같은 일반 도형도 측정 금속으로: 재질 measured_metal → 패키지는 도체(n, k)."""
    import zipfile

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    project = await make_project(client, "Seed metal")
    seed = {"id": "seed", "name": "seed", "type": "geometry", "shape": {"kind": "sphere", "size": [40, 40, 40]},
            "material": {"base_color": "#fae6ab", "roughness": 0.3, "metalness": 1, "measured_metal": "Au"}}
    await _scene(client, project["id"], {"objects": [seed], "camera": CAMERA})
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"target": "cloud_package", "output": "png", "still": True}})
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "ready", render
    assert [m["metal"] for m in render["report"]["materials"]] == ["Au"]
    archive = tmp_path / "p.zip"
    archive.write_bytes((await client.get(f"/renders/{render['id']}/files/cloud_package.zip")).content)
    pkg = json.loads(zipfile.ZipFile(archive).read("svs_cloud/package/package.json"))
    assert pkg["pieces"][0]["material"]["kind"] == "metal" and pkg["pieces"][0]["material"]["k"] == optics.conductor("Au")["k"]


def test_grow_keys_interpolate_and_validate():
    from app.projects.scene import Scene
    from app.render import timeline

    track = {"grow": [{"time": 1.0, "radius": 20.0}, {"time": 3.0, "radius": 140.0}]}
    assert timeline.grow_at(track, 0.0, "linear") == 20.0
    assert timeline.grow_at(track, 2.0, "linear") == pytest.approx(80.0)
    assert timeline.grow_at(track, 9.0, "linear") == 140.0
    assert timeline.grow_at({"grow": []}, 1.0, "linear") is None
    obj = _helicoid("ag", "Ag", 0)
    ok = {"objects": [obj], "animation": {"duration": 5, "tracks": [{"object_id": "ag", "grow": [{"time": 1, "radius": 20}]}]}}
    Scene.model_validate(ok)
    for bad in ([{"time": 6, "radius": 20}], [{"time": 1, "radius": -1}], [{"time": 1, "radius": 5}, {"time": 1, "radius": 6}]):
        with pytest.raises(ValueError):
            Scene.model_validate({**ok, "animation": {"duration": 5, "tracks": [{"object_id": "ag", "grow": bad}]}})


@pytest.mark.asyncio
async def test_package_frames_carry_grow_radius(client, app, tmp_path):
    import zipfile

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    project = await make_project(client, "Grow package")
    scene = {"objects": [_helicoid("ag", "Ag", 0)], "camera": CAMERA,
             "animation": {"duration": 1.0, "fps": 4, "interpolation": "linear", "tracks": [{"object_id": "ag", "grow": [{"time": 0, "radius": 20}, {"time": 1, "radius": 140}]}]}}
    await _scene(client, project["id"], scene)
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"target": "cloud_package", "output": "png"}})
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "ready", render
    archive = tmp_path / "g.zip"
    archive.write_bytes((await client.get(f"/renders/{render['id']}/files/cloud_package.zip")).content)
    pkg = json.loads(zipfile.ZipFile(archive).read("svs_cloud/package/package.json"))
    assert [f["objects"]["ag"]["grow"] for f in pkg["frames"]] == pytest.approx([20, 50, 80, 110])


@needs_blender
@pytest.mark.asyncio
async def test_real_render_grow_shows_only_inside_sphere(client, app):
    """자라나기 반지름이 작으면 금속이 화면 가운데 작은 부분만, 크면 넓게 보인다(Boolean 교집합)."""
    from io import BytesIO

    from PIL import Image

    app.state.settings = dataclasses.replace(app.state.settings, blender_path=BLENDER)
    sizes = []
    for radius in (25.0, 140.0):
        project = await make_project(client, f"Grow {radius}")
        scene = {"objects": [_helicoid("ag", "Au", 0)], "camera": CAMERA, "view": {"background": "#000000"},
                 "animation": {"duration": 1.0, "tracks": [{"object_id": "ag", "grow": [{"time": 0, "radius": radius}]}]}}
        await _scene(client, project["id"], scene)
        res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"resolution": "custom", "width": 96, "height": 54,
                                                                                       "output": "png", "still": True, "samples": 2,
                                                                                       "shading": "flat"}})
        await app.state.runner.drain()
        render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
        assert render["status"] == "ready", render
        image = Image.open(BytesIO((await client.get(f"/renders/{render['id']}/files/image.png")).content)).convert("L")
        sizes.append(int((np.asarray(image) > 20).sum()))
    assert 0 < sizes[0] < sizes[1] * 0.4, sizes
