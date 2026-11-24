"""논문 그림: 만들기(matplotlib) + API."""

import base64
import dataclasses
import io

import numpy as np
import pytest
from helpers import make_project, ready
from PIL import Image

from app.config import find_blender
from app.figures import compose
from app.figures.schemas import FigureSpec
from app.render import colors

BLENDER = find_blender()


def png_bytes(width=40, height=20, color=(10, 200, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def spec(**overrides) -> dict:
    base = FigureSpec(
        rows=1,
        cols=2,
        panels=[
            {
                "id": "a",
                "title": "Pressure",
                "annotations": [
                    {"kind": "text", "x": 0.1, "y": 0.1, "text": "inlet"},
                    {"kind": "arrow", "x": 0.2, "y": 0.2, "x2": 0.5, "y2": 0.5, "text": "flow"},
                    {"kind": "measure", "x": 0.0, "y": 0.5, "x2": 0.5, "y2": 0.5},
                ],
                "scale_bar": {"show": True, "length": 5, "unit": "mm"},
                "colorbar": {"show": True},
                "x_label": "x",
            },
            {"id": "b"},
        ],
        legend=[{"label": "simulation", "color": "#ff0000"}],
    ).model_dump()
    base.update(overrides)
    return base


IMAGE = {
    "array": np.zeros((100, 200, 3), np.uint8),
    "pixel_size": 0.1,
    "unit": "mm",
    "projection": "orthographic",
    "colorbars": [{"object_id": "o", "object": "o", "variable": "pressure", "component": None, "unit": "Pa",
                   "colormap": "viridis", "range": [0.0, 101325.0], "range_mode": "auto"}],
}


def test_colormap_matches_render_and_view_rule():
    cmap = compose.colormap("viridis")
    for t in (0.0, 0.3, 0.5, 1.0):
        assert cmap(t)[:3] == pytest.approx(colors.sample("viridis", t), abs=1.5 / 1024)


def test_colorbar_labels_keep_units():
    info = IMAGE["colorbars"][0]
    assert compose._colorbar_label(info) == "pressure [Pa]"
    assert compose._colorbar_label({**info, "unit": None}) == "pressure (unit not set)"
    assert compose._colorbar_label({**info, "variable": "U", "component": "magnitude", "unit": "m/s"}) == "U (magnitude) [m/s]"


@pytest.mark.parametrize(("fmt", "head"), [("png", b"\x89PNG"), ("tiff", b"II*\x00"), ("pdf", b"%PDF"), ("svg", b"<?xml")])
def test_formats(fmt, head):
    content, boxes, warnings = compose.compose(spec(dpi=100), {"a": IMAGE}, fmt)
    assert content.startswith(head)
    assert [b["id"] for b in boxes] == ["a", "b"]
    assert warnings == []


def test_svg_keeps_text_numbers_and_units():
    content, _, _ = compose.compose(spec(), {"a": IMAGE}, "svg")
    svg = content.decode()
    for text in ("Pressure", "inlet", "flow", "5 mm", "10 mm", "pressure [Pa]", "simulation", ">A<", ">B<"):
        assert text in svg, text


def test_tiff_has_requested_size():
    content, _, _ = compose.compose(spec(width_mm=50.8, height_mm=25.4, dpi=200), {"a": IMAGE}, "tiff")
    with Image.open(io.BytesIO(content)) as image:
        assert image.size == (400, 200)


def test_scale_and_measure_need_known_pixel_size():
    perspective = {**IMAGE, "projection": "perspective"}
    _, _, warnings = compose.compose(spec(), {"a": perspective}, "png")
    assert {w["code"] for w in warnings} == {"figure_scale_unknown", "figure_measure_pixels"}
    content, _, _ = compose.compose(spec(), {"a": perspective}, "svg")
    assert "5 mm" not in content.decode()


def test_missing_colorbar_is_reported():
    _, _, warnings = compose.compose(spec(), {"a": {**IMAGE, "colorbars": []}}, "png")
    assert {"code": "figure_colorbar_missing", "params": {"panel": "a"}} in warnings


def test_to_rgb():
    assert compose.to_rgb(np.full((2, 2), 65535, np.uint16)).tolist() == [[[255] * 3] * 2] * 2
    assert compose.to_rgb(np.zeros((2, 2, 4), np.uint8)).shape == (2, 2, 3)


@pytest.mark.parametrize(
    "bad",
    [
        {"rows": 1, "cols": 1, "panels": [{"id": "a"}, {"id": "b"}]},
        {"panels": [{"id": "a"}, {"id": "a"}], "cols": 2},
        {"width_mm": 5},
        {"panels": [{"id": "a", "source": {"kind": "render"}}]},
        {"panels": [{"id": "a", "annotations": [{"kind": "arrow", "x": 0, "y": 0}]}]},
        {"panels": [{"id": "a", "annotations": [{"kind": "text", "x": 2, "y": 0}]}]},
    ],
)
def test_spec_rejects(bad):
    with pytest.raises(Exception):
        FigureSpec.model_validate(bad)


# --- API ---


@pytest.mark.asyncio
async def test_figure_api_with_uploaded_image(client):
    project = await make_project(client)
    res = await client.post(f"/projects/{project['id']}/figure-assets", files={"file": ("photo.png", png_bytes())})
    assert res.status_code == 201, res.text
    asset = res.json()
    assert (asset["width"], asset["height"]) == (40, 20)
    figure = (await client.post(f"/projects/{project['id']}/figures", json={"name": "Fig 1"})).json()
    body = {"name": "Fig 1", "spec": {"panels": [{"id": "p1", "source": {"kind": "image", "asset_id": asset["id"], "pixel_size": 2, "unit": "µm"},
                                                   "scale_bar": {"show": True, "length": 20, "unit": "µm"}}]}}
    saved = await client.put(f"/figures/{figure['id']}", json=body)
    assert saved.status_code == 200, saved.text
    preview = (await client.post(f"/figures/{figure['id']}/preview")).json()
    assert preview["warnings"] == []
    assert base64.b64decode(preview["image"]).startswith(b"\x89PNG")
    assert preview["panels"][0]["id"] == "p1" and len(preview["panels"][0]["box"]) == 4
    for fmt, head in (("pdf", b"%PDF"), ("svg", b"<?xml"), ("tiff", b"II*\x00"), ("png", b"\x89PNG")):
        out = await client.get(f"/figures/{figure['id']}/export", params={"format": fmt})
        assert out.status_code == 200 and out.content.startswith(head)
        assert "attachment" in out.headers["content-disposition"]
    svg = (await client.get(f"/figures/{figure['id']}/export", params={"format": "svg"})).text
    assert "20 µm" in svg
    assert [f["id"] for f in (await client.get(f"/projects/{project['id']}/figures")).json()] == [figure["id"]]
    assert (await client.delete(f"/figures/{figure['id']}")).status_code == 204


@pytest.mark.asyncio
async def test_bad_images_and_foreign_sources(client):
    project = await make_project(client)
    other = await make_project(client, "Other")
    res = await client.post(f"/projects/{project['id']}/figure-assets", files={"file": ("x.png", b"not an image")})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "figure_image_invalid"
    asset = (await client.post(f"/projects/{other['id']}/figure-assets", files={"file": ("p.png", png_bytes())})).json()
    figure = (await client.post(f"/projects/{project['id']}/figures", json={"name": "F"})).json()
    res = await client.put(f"/figures/{figure['id']}", json={"name": "F", "spec": {"panels": [{"id": "a", "source": {"kind": "image", "asset_id": asset["id"]}}]}})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "figure_asset_unknown"
    res = await client.put(f"/figures/{figure['id']}", json={"name": "F", "spec": {"panels": [{"id": "a", "source": {"kind": "render", "render_id": 99}}]}})
    assert res.json()["detail"]["code"] == "figure_render_unknown"
    assert (await client.get("/figures/999")).status_code == 404


@pytest.fixture
def settings(settings):
    return dataclasses.replace(settings, blender_path=BLENDER)


@pytest.mark.skipif(BLENDER is None, reason="Blender not installed")
@pytest.mark.asyncio
async def test_orthographic_render_gives_exact_scale_and_colorbar(client, app):
    """정사영 한 장 렌더 → 그림 패널: 축척 막대 · 색 막대(값 · 단위 그대로)."""
    project = await make_project(client)
    points = await ready(client, app, project["id"], "p.csv", b"x [m],y [m],z [m],T [K]\n0,0,0,280\n1,0,0,300\n0,1,0,320\n")
    scene = {"objects": [{"id": "pts", "name": "pts", "type": "dataset", "parent_id": None,
                          "data": {"dataset_id": points["id"], "variable": "point:T", "color_map": "inferno"}}],
             "camera": {"position": [0.5, 0.5, 5], "target": [0.5, 0.5, 0], "fov": 40}}
    current = (await client.get(f"/projects/{project['id']}")).json()
    await client.put(f"/projects/{project['id']}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": {
        "resolution": "custom", "width": 64, "height": 48, "output": "png", "still": True, "samples": 1, "projection": "orthographic"}})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "ready", render
    report = render["report"]
    assert report["projection"] == "orthographic" and report["length_unit"] == "m"
    assert report["colorbars"][0]["unit"] == "K" and report["colorbars"][0]["range"] == [280.0, 320.0]
    figure = (await client.post(f"/projects/{project['id']}/figures", json={"name": "T map"})).json()
    body = {"name": "T map", "spec": {"panels": [{"id": "a", "source": {"kind": "render", "render_id": render["id"]},
                                                  "colorbar": {"show": True}, "scale_bar": {"show": True, "length": 0.5}}]}}
    assert (await client.put(f"/figures/{figure['id']}", json=body)).status_code == 200
    svg = (await client.get(f"/figures/{figure['id']}/export", params={"format": "svg"})).text
    assert "T [K]" in svg and "0.5 m" in svg
    preview = (await client.post(f"/figures/{figure['id']}/preview")).json()
    assert preview["warnings"] == []
