"""렌더: 꾸러미(Blender 없이) + Blender 로 실제 그리기(설치돼 있을 때만)."""

import dataclasses
import io
import json
import re
import zipfile
from pathlib import Path

import numpy as np
import pytest
import pytest_asyncio
from helpers import make_project, ready, vtk_bytes

from app.config import find_blender
from app.render import colors, package

BLENDER = find_blender()
needs_blender = pytest.mark.skipif(BLENDER is None, reason="Blender not installed (tools/blender-*)")
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"


# --- 화면과 같은 표인지 ---


def test_colormap_tables_match_frontend():
    source = (FRONTEND / "lib" / "colormaps.ts").read_text(encoding="utf-8")
    for name, stops in colors.COLOR_MAP_STOPS.items():
        found = re.search(rf"{name}: \[([^\]]*)\]", source)
        assert found, name
        assert re.findall(r'"(#[0-9a-fA-F]{6})"', found.group(1)) == stops


def test_element_colors_match_frontend():
    source = (FRONTEND / "features" / "editor" / "molecules" / "molecule.ts").read_text(encoding="utf-8")
    table = dict((int(z), c) for z, c in re.findall(r'(\d+): "(#[0-9A-Fa-f]{6})"', source))
    assert table == colors.ELEMENT_COLORS


def test_sample_matches_frontend_rule():
    assert colors.sample("grayscale", 0.25) == pytest.approx((0.25, 0.25, 0.25))
    assert colors.sample("viridis", 0) == pytest.approx(colors.hex_to_rgb("#440154"))
    assert colors.sample("viridis", 2) == pytest.approx(colors.hex_to_rgb("#fde725"))


def test_resolution_and_component_rules():
    assert package.resolution({"resolution": "4k"}) == (3840, 2160)
    assert package.resolution({"resolution": "custom", "width": 100, "height": 50}) == (100, 50)
    assert package.effective_component(3, None) == "magnitude"
    assert package.effective_component(3, 5) == "magnitude"
    assert package.effective_component(3, 1) == 1
    v = np.array([[3.0, 4.0, 0.0]])
    assert package.pick(v, 3, None).tolist() == [5.0]
    binding = {"range": {"mode": "custom", "min": 1, "max": 2}, "component": None}
    assert package.color_range({"min": [0], "max": [9]}, 1, binding) == (1, 2)
    auto = {"range": {"mode": "auto", "min": None, "max": None}, "component": None}
    assert package.color_range({"min": [0], "max": [9]}, 1, auto) == (0, 9)


# --- API ---

BOX = {
    "id": "box", "name": "box", "type": "geometry", "parent_id": None,
    "material": {"base_color": "#ff0000", "roughness": 0.5, "metalness": 0.0},
    "shape": {"kind": "box", "size": [2, 2, 2]},
}
CAMERA = {"position": [0, 0, 6], "target": [0, 0, 0], "fov": 50}


@pytest.fixture
def settings(settings):
    """Blender 경로를 넣은 설정(없으면 None 그대로)."""
    return dataclasses.replace(settings, blender_path=BLENDER)


@pytest_asyncio.fixture
async def project(client):
    return await make_project(client, "Render test")


async def save_scene(client, project_id: int, scene: dict) -> None:
    """장면 통째로 저장."""
    current = (await client.get(f"/projects/{project_id}")).json()
    res = await client.put(f"/projects/{project_id}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert res.status_code == 200, res.text


async def _render(client, app, project_id: int, **settings) -> dict:
    res = await client.post(f"/projects/{project_id}/renders", json={"settings": settings})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    return (await client.get(f"/renders/{res.json()['render']['id']}")).json()


@pytest.mark.asyncio
async def test_render_unavailable_without_blender(client, app, project):
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {}})
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "render_unavailable"


@pytest.mark.asyncio
async def test_render_settings_validated(client, project):
    for bad in ({"output": "mp4", "still": True}, {"resolution": "custom", "width": 101, "height": 50, "output": "mp4"},
                {"transparent": True, "output": "mp4"}, {"samples": 0}, {"resolution": "8k"}):
        res = await client.post(f"/projects/{project['id']}/renders", json={"settings": bad})
        assert res.status_code == 422, bad


@pytest.mark.asyncio
async def test_too_many_frames_rejected(client, app, project):
    if BLENDER is None:
        pytest.skip("needs Blender path to reach the frame check")
    app.state.settings = dataclasses.replace(app.state.settings, max_render_frames=10)
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {"duration": 1, "fps": 30}})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "render_too_many_frames"


@pytest.mark.asyncio
async def test_package_without_blender(client, app, project, tmp_path):
    """꾸러미 단계만: 도형 · 점 · 메시 · 분자 · 볼륨 경고 · 프레임 상태."""
    import pyvista as pv
    from rdkit import Chem
    from rdkit.Chem import AllChem

    from app.render.router import build_plan

    sphere = pv.Sphere(radius=1.0, theta_resolution=12, phi_resolution=8)
    sphere.point_data["h"] = np.asarray(sphere.points)[:, 2].copy()
    mesh = await ready(client, app, project["id"], "s.vtp", vtk_bytes(sphere, "vtp", tmp_path))
    points = await ready(client, app, project["id"], "p.csv", b"x,y,z,f\n0,0,0,1\n1,0,0,2\n0,1,0,nan\n")
    mol = Chem.AddHs(Chem.MolFromSmiles("N[C@@H](C)C(=O)O"))
    AllChem.EmbedMolecule(mol, randomSeed=1)
    molecule = await ready(client, app, project["id"], "a.mol", Chem.MolToMolBlock(mol).encode())

    def data_obj(oid, dataset, variable):
        return {"id": oid, "name": oid, "type": "dataset", "parent_id": None,
                "data": {"dataset_id": dataset["id"], "variable": variable, "color_map": "viridis"}}

    scene = {
        "objects": [BOX, data_obj("mesh", mesh, "point:h"), data_obj("pts", points, "point:f"), data_obj("mol", molecule, None)],
        "camera": CAMERA,
        "animation": {"duration": 1, "fps": 2, "tracks": [{"object_id": "box", "transform": [
            {"time": 0, "position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]},
            {"time": 1, "position": [2, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1], "visible": False},
        ]}]},
    }
    await save_scene(client, project["id"], scene)
    from app.projects.models import Project

    async with app.state.db.sessions() as session:
        plan = await build_plan(session, app.state.storage, await session.get(Project, project["id"]))
    out = tmp_path / "pkg"
    out.mkdir()
    settings = {"resolution": "custom", "width": 64, "height": 32, "output": "png", "still": False, "time": 0, "fps": None,
                "duration": None, "samples": 1, "shading": "flat", "shadows": "none", "anti_aliasing": "standard",
                "denoise": False, "transparent": False}
    report = package.build(plan, out, settings, 1_000_000)
    pkg = json.loads((out / "package.json").read_text(encoding="utf-8"))
    assert report["frames"] == 2 and len(pkg["frames"]) == 2
    kinds = {p["object"]: [] for p in pkg["pieces"]}
    for p in pkg["pieces"]:
        kinds[p["object"]].append(p["material"]["kind"])
    assert kinds == {"box": ["solid"], "mesh": ["map"], "pts": ["map"], "mol": ["colors", "solid"]}
    pts = next(p for p in pkg["pieces"] if p["object"] == "pts")
    with np.load(out / pts["file"]) as data:
        assert data["nan"].max() == 1.0 and np.isfinite(data["values"]).all()
    assert pkg["frames"][1]["objects"]["box"]["position"] == pytest.approx([1, 0, 0])
    assert pkg["frames"][0]["objects"]["box"]["visible"] is True
    assert pkg["frames"][0]["objects"]["pts"]["range"] == [1.0, 2.0]
    assert pkg["lights"]["default"] is True


@needs_blender
@pytest.mark.asyncio
async def test_flat_render_reproduces_exact_colors(client, app, project):
    """발광으로 그리면 픽셀 색이 재질 색 그대로(톤 매핑 없음)."""
    from PIL import Image

    await save_scene(client, project["id"], {"objects": [BOX], "camera": CAMERA, "view": {"background": "#102030"}})
    render = await _render(client, app, project["id"], resolution="custom", width=48, height=32, output="png", still=True,
                           samples=4, shading="flat", anti_aliasing="off")
    assert render["status"] == "ready", render
    assert render["outputs"][0]["kind"] == "image"
    res = await client.get(f"/renders/{render['id']}/files/image.png")
    assert res.status_code == 200
    image = Image.open(io.BytesIO(res.content)).convert("RGB")
    assert image.size == (48, 32)
    assert image.getpixel((24, 16)) == (255, 0, 0)
    assert image.getpixel((1, 1)) == (0x10, 0x20, 0x30)


@needs_blender
@pytest.mark.asyncio
async def test_mp4_render_and_progress(client, app, project):
    await save_scene(client, project["id"], {"objects": [BOX], "camera": CAMERA, "animation": {"duration": 0.2, "fps": 10}})
    render = await _render(client, app, project["id"], resolution="custom", width=32, height=32, output="mp4", samples=1)
    assert render["status"] == "ready", render
    assert render["report"]["frames"] == 2
    video = render["outputs"][0]
    assert video["kind"] == "video" and video["filename"] == "video.mp4" and video["size"] > 0
    head = (await client.get(f"/renders/{render['id']}/files/video.mp4")).content[:12]
    assert head[4:8] == b"ftyp"
    job = (await client.get(f"/jobs/{render['job_id']}")).json()
    assert job["status"] == "succeeded" and job["progress"] == 1


@needs_blender
@pytest.mark.asyncio
async def test_png_sequence_zip(client, app, project):
    await save_scene(client, project["id"], {"objects": [BOX], "camera": CAMERA, "animation": {"duration": 0.3, "fps": 10}})
    render = await _render(client, app, project["id"], resolution="custom", width=16, height=16, output="png", samples=1)
    assert render["status"] == "ready", render
    content = (await client.get(f"/renders/{render['id']}/files/frames.zip")).content
    names = zipfile.ZipFile(io.BytesIO(content)).namelist()
    assert names == ["frame_00000.png", "frame_00001.png", "frame_00002.png"]


@pytest.mark.asyncio
async def test_render_files_only_listed_names(client, app, project):
    from app.render.models import Render

    async with app.state.db.sessions() as session:
        session.add(Render(project_id=project["id"], settings={}, status="ready", outputs=[{"kind": "image", "filename": "image.png", "size": 1}]))
        await session.commit()
    rid = (await client.get("/renders")).json()[0]["id"]
    assert (await client.get(f"/renders/{rid}/files/..%2Fpackage.json")).status_code == 404
    assert (await client.get(f"/renders/{rid}/files/other.png")).status_code == 404
    assert (await client.get(f"/renders/{rid}/files/image.png")).status_code == 410
    assert (await client.delete(f"/renders/{rid}")).status_code == 204
    assert (await client.get(f"/renders/{rid}")).status_code == 404
