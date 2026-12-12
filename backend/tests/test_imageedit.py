"""그림 파일 편집: 픽셀 계산(화면과 같은 고정 값) · 편집 순서 · 내보내기 · 제출처 잠금 · 편집 기록."""

import io
import json
from pathlib import Path

import matplotlib
import numpy as np
import pytest
from helpers import make_project
from PIL import Image, ImageDraw, ImageFont

from app.imageedit import pixels, render

# 화면 테스트(frontend/src/features/imageedit/pixels.test.ts)와 같은 값이어야 한다.
LUT_CASES = {
    (0, 0, 1.0): {0: 0, 64: 64, 128: 128, 200: 200, 255: 255},
    (20, 30, 1.5): {0: 0, 64: 108, 128: 182, 200: 250, 255: 255},
    (-40, -50, 0.7): {0: 4, 64: 21, 128: 46, 200: 79, 255: 109},
}


@pytest.mark.parametrize("params", list(LUT_CASES))
def test_tone_lut_fixed_values(params):
    lut = pixels.tone_lut(*params)
    assert {i: int(lut[i]) for i in LUT_CASES[params]} == LUT_CASES[params]


def test_neutral_adjust_keeps_pixels():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (7, 9, 4), dtype=np.uint8)
    assert np.array_equal(pixels.apply_all(img, [], {"brightness": 0, "contrast": 0, "gamma": 1.0}), img)


def test_grayscale_formula_and_alpha_kept():
    img = np.array([[[255, 0, 0, 10], [0, 255, 0, 20], [0, 0, 255, 30], [10, 20, 30, 40]]], np.uint8)
    out = pixels.grayscale(img)
    assert out[0, :, 0].tolist() == [76, 150, 29, 18]
    assert out[0, :, 3].tolist() == [10, 20, 30, 40]


def ramp(h=4, w=6):
    """픽셀마다 다른 값(어디로 옮겨졌는지 알 수 있게)."""
    a = np.zeros((h, w, 4), np.uint8)
    a[..., 0] = np.arange(w)[None, :]
    a[..., 1] = np.arange(h)[:, None]
    a[..., 3] = 255
    return a


def test_rotate_clockwise_and_flip():
    img = ramp()
    out = pixels.apply_op(img, {"kind": "rotate", "turns": 1})
    assert out.shape == (6, 4, 4)
    # 시계 방향: 왼쪽 아래(0, h-1) 가 왼쪽 위로
    assert out[0, 0, :2].tolist() == [0, 3]
    assert out[0, 3, :2].tolist() == [0, 0]
    assert pixels.apply_op(img, {"kind": "flip", "axis": "h"})[0, 0, 0] == 5
    assert pixels.apply_op(img, {"kind": "flip", "axis": "v"})[0, 0, 1] == 3


def test_crop_rounds_and_clips():
    out = pixels.apply_op(ramp(), {"kind": "crop", "x": 1.4, "y": -3, "w": 100, "h": 4.6})
    assert out.shape == (2, 5, 4)  # y 는 0 부터, 끝은 반올림(1.6 → 2)
    assert out[0, 0, 0] == 1
    with pytest.raises(pixels.OpError):
        pixels.apply_op(ramp(), {"kind": "crop", "x": 50, "y": 0, "w": 3, "h": 3}, 2)


def test_partial_ops_only_touch_their_box():
    img = np.full((10, 10, 4), 100, np.uint8)
    img[..., 3] = 255
    out = pixels.apply_op(img, {"kind": "region_adjust", "x": 2, "y": 2, "w": 3, "h": 3, "brightness": 50, "contrast": 0})
    assert out[3, 3, 0] == int(pixels.tone_lut(50, 0)[100]) and out[0, 0, 0] == 100
    out = pixels.apply_op(img, {"kind": "erase", "x": 0, "y": 0, "w": 2, "h": 2, "color": "#ff0000"})
    assert out[1, 1, :3].tolist() == [255, 0, 0] and out[2, 2, 0] == 100
    src = ramp(10, 10)
    out = pixels.apply_op(src, {"kind": "clone", "x": 0, "y": 0, "w": 3, "h": 3, "dx": 8, "dy": 8})
    assert out[8, 8, :2].tolist() == [0, 0] and out[9, 9, :2].tolist() == [1, 1]  # 그림 밖으로 나간 부분은 잘림


def test_16bit_is_reduced_with_warning():
    a = np.array([[0, 257, 65535]], np.uint16)
    rgba, warnings = pixels.to_rgba(a)
    assert rgba[0, :, 0].tolist() == [0, 1, 255] and rgba[0, 0, 3] == 255
    assert warnings == ["image_16bit_reduced"]


def png_bytes(w=60, h=40, color=(10, 200, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


def tiff16_bytes() -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.full((20, 30), 40000, np.uint16)).save(buf, format="TIFF")
    return buf.getvalue()


async def new_doc(client, project_id: int, content: bytes = None, filename="photo.png") -> dict:
    asset = (await client.post(f"/projects/{project_id}/figure-assets", files={"file": (filename, content or png_bytes())})).json()
    res = await client.post(f"/projects/{project_id}/image-docs", json={"name": "Fig 2b", "asset_id": asset["id"]})
    assert res.status_code == 201, res.text
    return res.json()


async def set_venue(client, project_id: int, venue):
    project = (await client.get(f"/projects/{project_id}")).json()
    scene = {**project["scene"], "publication": {"venue": venue, "custom": None, "approvals": []}}
    res = await client.put(f"/projects/{project_id}/scene", json={"scene": scene, "base_revision": project["scene_revision"]})
    assert res.status_code == 200, res.text


SPEC = {
    "ops": [{"kind": "crop", "x": 5, "y": 5, "w": 50, "h": 30}, {"kind": "rotate", "turns": 1}],
    "adjust": {"brightness": 10, "contrast": 0, "gamma": 1.0, "grayscale": False},
    "layers": [
        {"id": "t1", "kind": "text", "x": 2, "y": 2, "text": "a", "size": 12, "color": "#000000", "bold": True},
        {"id": "a1", "kind": "arrow", "x1": 5, "y1": 40, "x2": 20, "y2": 20, "color": "#ff0000", "width": 2, "head": 8},
        {"id": "s1", "kind": "scale_bar", "x": 3, "y": 45, "length": 2, "color": "#ffffff"},
    ],
    "calibration": {"pixel_size": 0.1, "unit": "µm"},
    "dpi": 300,
}


@pytest.mark.asyncio
async def test_create_save_and_export_all_formats(client):
    project = await make_project(client)
    doc = await new_doc(client, project["id"])
    assert doc["spec"]["ops"] == [] and doc["spec"]["adjust"]["gamma"] == 1.0
    res = await client.put(f"/image-docs/{doc['id']}", json={"name": "Fig 2b edited", "spec": SPEC})
    assert res.status_code == 200, res.text
    png = await client.get(f"/image-docs/{doc['id']}/export?format=png")
    assert png.status_code == 200
    image = Image.open(io.BytesIO(png.content))
    assert image.size == (30, 50)  # 자른 뒤 시계 방향 90°
    assert round(image.info["dpi"][0]) == 300
    tiff = await client.get(f"/image-docs/{doc['id']}/export?format=tiff")
    assert Image.open(io.BytesIO(tiff.content)).size == (30, 50)
    svg = await client.get(f"/image-docs/{doc['id']}/export?format=svg")
    assert "<svg" in svg.text and "a</text>" in svg.text  # 글자가 글자로 남음(svg.fonttype none)
    pdf = await client.get(f"/image-docs/{doc['id']}/export?format=pdf")
    assert pdf.content.startswith(b"%PDF")
    assert 'filename="Fig_2b_edited.pdf"' in pdf.headers["content-disposition"]


@pytest.mark.asyncio
async def test_png_export_keeps_edited_pixels_exactly(client):
    """레이어가 없으면 내보낸 PNG 픽셀 = 편집 계산 결과(다시 샘플링 없음)."""
    project = await make_project(client)
    rng = np.random.default_rng(1)
    arr = rng.integers(0, 256, (25, 35, 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    doc = await new_doc(client, project["id"], buf.getvalue())
    spec = {**SPEC, "layers": [], "ops": [{"kind": "flip", "axis": "h"}], "adjust": {"brightness": -20, "contrast": 40, "gamma": 1.3, "grayscale": False}}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": spec})
    out = np.asarray(Image.open(io.BytesIO((await client.get(f"/image-docs/{doc['id']}/export?format=png")).content)).convert("RGB"))
    rgba, _ = pixels.to_rgba(arr)
    expected = pixels.apply_all(rgba, spec["ops"], spec["adjust"])[..., :3]
    assert np.array_equal(out, expected)


@pytest.mark.asyncio
async def test_layers_change_pixels_only_where_drawn(client):
    project = await make_project(client)
    doc = await new_doc(client, project["id"], png_bytes(100, 80, (255, 255, 255)))
    spec = {"layers": [{"id": "r", "kind": "rect", "x": 10, "y": 10, "w": 20, "h": 20, "color": "#000000", "width": 0, "fill": "#0000ff"}]}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": spec})
    out = np.asarray(Image.open(io.BytesIO((await client.get(f"/image-docs/{doc['id']}/export?format=png")).content)).convert("RGB"))
    assert out[20, 20].tolist() == [0, 0, 255]
    assert out[60, 60].tolist() == [255, 255, 255]


@pytest.mark.asyncio
async def test_venue_locks_partial_edits_but_not_whole_image(client):
    project = await make_project(client)
    doc = await new_doc(client, project["id"])
    partial = {"ops": [{"kind": "erase", "x": 0, "y": 0, "w": 5, "h": 5, "color": "#ffffff"}]}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": partial})
    assert (await client.get(f"/image-docs/{doc['id']}/export?format=png")).status_code == 200  # 제출처 없음 → 자유
    await set_venue(client, project["id"], "nature_portfolio")
    res = await client.get(f"/image-docs/{doc['id']}/export?format=png")
    assert res.status_code == 422 and res.json()["detail"]["code"] == "image_partial_locked"
    assert res.json()["detail"]["params"] == {"venue": "nature_portfolio", "count": 1, "content": "research_image"}
    # 편집 기록은 언제나 받을 수 있고, 부분 보정이 적혀 있다
    record = (await client.get(f"/image-docs/{doc['id']}/export?format=json")).json()
    assert record["partial_ops"] == [{"index": 0, "kind": "erase"}] and record["venue"] == "nature_portfolio"
    assert record["content"] == "research_image"
    # 데이터 그래프 그림도 잠금, 직접 그린 모식도는 손 편집이 자유
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": {**partial, "content": "chart"}})
    assert (await client.get(f"/image-docs/{doc['id']}/export?format=png")).status_code == 422
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": {**partial, "content": "illustration"}})
    assert (await client.get(f"/image-docs/{doc['id']}/export?format=png")).status_code == 200
    # 전체 보정 · 자르기만 있으면 제출처가 있어도 내보낸다
    whole = {"ops": [{"kind": "crop", "x": 0, "y": 0, "w": 10, "h": 10}], "adjust": {"brightness": 30, "contrast": 0, "gamma": 1.0, "grayscale": True}}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": whole})
    assert (await client.get(f"/image-docs/{doc['id']}/export?format=png")).status_code == 200


@pytest.mark.asyncio
async def test_record_has_original_hash_and_result(client):
    project = await make_project(client)
    doc = await new_doc(client, project["id"], tiff16_bytes(), "scan.tif")
    record = (await client.get(f"/image-docs/{doc['id']}/export?format=json")).json()
    assert len(record["original"]["sha256"]) == 64
    assert record["original"]["format"] == "TIFF"
    assert record["original"]["conversion_warnings"] == ["image_16bit_reduced"]
    assert record["result"] == {"width": 30, "height": 20, "pixels_sha256": record["result"]["pixels_sha256"]}
    assert "brightness / 200" in record["formula"]
    res = await client.get(f"/image-docs/{doc['id']}/source")
    assert res.headers["content-type"] == "image/png" and res.headers["x-image-warnings"] == "image_16bit_reduced"
    assert Image.open(io.BytesIO(res.content)).size == (30, 20)
    json.dumps(record)


@pytest.mark.asyncio
async def test_errors(client):
    project = await make_project(client)
    other = await make_project(client, "other")
    asset = (await client.post(f"/projects/{other['id']}/figure-assets", files={"file": ("p.png", png_bytes())})).json()
    res = await client.post(f"/projects/{project['id']}/image-docs", json={"name": "x", "asset_id": asset["id"]})
    assert res.json()["detail"]["code"] == "figure_asset_unknown"
    doc = await new_doc(client, project["id"])
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": {"ops": [{"kind": "crop", "x": 500, "y": 0, "w": 5, "h": 5}]}})
    res = await client.get(f"/image-docs/{doc['id']}/export?format=png")
    assert res.json()["detail"] == {"code": "image_op_outside", "params": {"index": 1, "kind": "crop"}}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": {"layers": [{"id": "s", "kind": "scale_bar", "x": 1, "y": 30, "length": 5}]}})
    res = await client.get(f"/image-docs/{doc['id']}/export?format=png")
    assert res.json()["detail"]["code"] == "image_scale_bar_needs_calibration"
    bad = await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": {"ops": [{"kind": "rotate", "turns": 4}]}})
    assert bad.status_code == 422
    assert (await client.get("/image-docs/9999")).json()["detail"]["code"] == "image_doc_not_found"
    assert (await client.delete(f"/image-docs/{doc['id']}")).status_code == 204
    assert len((await client.get("/image-docs")).json()) == 0


def test_scale_bar_pixels():
    assert render.scale_bar_pixels({"length": 2}, {"pixel_size": 0.1, "unit": "µm"}) == pytest.approx(20)
    with pytest.raises(render.ScaleBarError):
        render.scale_bar_pixels({"length": 2}, None)


# ---- 12/11 포토샵 비교 보강: 레벨 · 채도 · 반전 · 단색 · 여백 · 확대 삽입 · 레이어 순서 ----

# 화면 pixels.test.ts 와 같은 값
LEVEL_CASES = {
    (0, 0, 1.0, 30, 200): {0: 0, 30: 0, 64: 51, 128: 147, 200: 255, 255: 255},
    (10, 20, 1.2, 16, 235): {0: 0, 64: 70, 128: 158, 200: 246, 255: 255},
}


@pytest.mark.parametrize("params", list(LEVEL_CASES))
def test_levels_in_lut(params):
    lut = pixels.tone_lut(*params)
    assert {i: int(lut[i]) for i in LEVEL_CASES[params]} == LEVEL_CASES[params]


def test_saturation_invert_tint_fixed_values():
    a = np.array([[[200, 100, 50, 255], [10, 220, 90, 7]]], np.uint8)
    assert pixels.saturate(a, 50)[0, :, :3].tolist() == [[238, 88, 13], [0, 255, 64]]
    assert pixels.saturate(a, -100)[0, :, :3].tolist() == [[124, 124, 124], [142, 142, 142]]
    assert pixels.tint(a, "#ff00ff")[0, :, :3].tolist() == [[124, 0, 124], [142, 0, 142]]
    out = pixels.apply_all(a, [], {"invert": True})
    assert out[0, 0, :3].tolist() == [55, 155, 205] and out[0, 1, 3] == 7


def test_adjust_order_levels_then_tint():
    a = np.array([[[100, 100, 100, 255]]], np.uint8)
    out = pixels.apply_all(a, [], {"black": 50, "white": 150, "tint": "green"})
    assert out[0, 0, :3].tolist() == [0, 128, 0]  # 레벨로 128 → 초록 단색


def test_pad_keeps_pixels_and_fills():
    img = ramp(2, 3)
    out = pixels.apply_op(img, {"kind": "pad", "top": 1, "right": 2, "bottom": 0, "left": 1, "color": "#ff0000"})
    assert out.shape == (3, 6, 4)
    assert out[0, 0, :3].tolist() == [255, 0, 0]
    assert np.array_equal(out[1:, 1:4], img)


@pytest.mark.asyncio
async def test_inset_magnifies_exact_pixels(client):
    project = await make_project(client)
    arr = np.zeros((40, 60, 3), np.uint8)
    arr[0:2, 0:2] = [[[255, 0, 0], [0, 255, 0]], [[0, 0, 255], [255, 255, 255]]]
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    doc = await new_doc(client, project["id"], buf.getvalue())
    spec = {"layers": [{"id": "i", "kind": "inset", "sx": 0, "sy": 0, "sw": 2, "sh": 2, "x": 30, "y": 10, "w": 20, "width": 0, "show_source": False}]}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": spec})
    out = np.asarray(Image.open(io.BytesIO((await client.get(f"/image-docs/{doc['id']}/export?format=png")).content)).convert("RGB"))
    # 2×2 → 20×20: 칸마다 10×10 같은 색(다시 계산 없음)
    assert out[15, 35].tolist() == [255, 0, 0] and out[15, 45].tolist() == [0, 255, 0]
    assert out[25, 35].tolist() == [0, 0, 255] and out[25, 45].tolist() == [255, 255, 255]
    bad = {"layers": [{"id": "i", "kind": "inset", "sx": 500, "sy": 0, "sw": 2, "sh": 2, "x": 0, "y": 0, "w": 20}]}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": bad})
    assert (await client.get(f"/image-docs/{doc['id']}/export?format=png")).json()["detail"]["code"] == "image_inset_outside"


@pytest.mark.asyncio
async def test_layer_order_is_list_order(client):
    """뒤에 있는 레이어가 위(종류와 상관없이). 예전에는 글자가 늘 도형 위에 그려졌음."""
    project = await make_project(client)
    doc = await new_doc(client, project["id"], png_bytes(200, 120, (255, 255, 255)))
    text = {"id": "t", "kind": "text", "x": 20, "y": 20, "text": "██████", "size": 60, "color": "#000000"}
    box = {"id": "b", "kind": "rect", "x": 10, "y": 10, "w": 180, "h": 100, "color": "#000000", "width": 0, "fill": "#ff0000"}
    await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": {"layers": [text, box]}})
    out = np.asarray(Image.open(io.BytesIO((await client.get(f"/image-docs/{doc['id']}/export?format=png")).content)).convert("RGB"))
    assert out[45, 60].tolist() == [255, 0, 0]  # 네모가 글자를 덮음


@pytest.mark.asyncio
async def test_text_options_and_dashes_export(client):
    project = await make_project(client)
    doc = await new_doc(client, project["id"])
    spec = {"layers": [
        {"id": "t", "kind": "text", "x": 2, "y": 2, "text": "µm² α", "size": 12, "italic": True, "font": "serif", "background": "#ffffff"},
        {"id": "a", "kind": "arrow", "x1": 5, "y1": 30, "x2": 50, "y2": 30, "dash": True, "both": True, "width": 2, "head": 6},
    ], "adjust": {"black": 10, "white": 240, "saturation": -30, "invert": True, "tint": "magenta"},
        "ops": [{"kind": "pad", "top": 5, "right": 5, "bottom": 5, "left": 5, "color": "#000000"}]}
    res = await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": spec})
    assert res.status_code == 200, res.text
    for fmt in ("png", "svg", "pdf"):
        assert (await client.get(f"/image-docs/{doc['id']}/export?format={fmt}")).status_code == 200
    assert Image.open(io.BytesIO((await client.get(f"/image-docs/{doc['id']}/export?format=png")).content)).size == (70, 50)
    bad = await client.put(f"/image-docs/{doc['id']}", json={"name": "x", "spec": {"adjust": {"black": 200, "white": 100}}})
    assert bad.status_code == 422


def _ink(text: str, **extra) -> tuple[int, int, int, int]:
    """글자 레이어만 그렸을 때 칠해진 부분의 (왼쪽, 위, 오른쪽, 아래)."""
    spec = {"dpi": 300, "layers": [{"id": "t", "kind": "text", "x": 200, "y": 200, "text": text, "size": 100, "color": "#000000", **extra}]}
    out = np.asarray(render.overlay_rgba(spec, 600, 600))[..., 3]
    ys, xs = np.nonzero(out > 128)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def test_text_sits_where_the_browser_puts_it():
    """화면(text-before-edge)과 같은 자리: 밑줄은 y + 글꼴 ascent × 크기, 돌리면 왼쪽 위를 축으로."""
    assert abs(_ink("H")[3] - (200 + 92.8)) <= 2
    assert abs(_ink("H", font="serif", bold=True)[3] - (200 + render.font_extent("serif", True, False)[0] * 100)) <= 2
    assert abs(_ink("H\nH")[3] - (200 + 92.8 + 115)) <= 2
    # 배경 상자: 위 · 아래로 글꼴 높이 + 여백 0.15
    left, top, right, bottom = _ink("H\nHH", background="#ffffff")
    assert abs(left - 185) <= 1 and abs(top - 185) <= 1 and abs(bottom - (200 + (0.928 + 0.236 + 1.15 + 0.15) * 100)) <= 2
    assert right - _ink("HH")[2] in range(8, 30)
    # 시계 방향 90°: 밑줄이 왼쪽으로 간다
    assert abs(_ink("H", rotation=90)[0] - (200 - 92.8)) <= 2


def _schematic():
    """물체 둘(점으로 찍은 껍질 · 네모), 화살표, 글자 두 줄."""
    page = Image.new("RGB", (1200, 600), "#ffffff")
    d = ImageDraw.Draw(page)
    d.rectangle((100, 200, 260, 360), fill="#b08040")
    for k in range(240):
        a = k / 240 * 2 * np.pi
        x, y = 960 + 120 * np.cos(a), 280 + 120 * np.sin(a)
        d.rectangle((x, y, x + 1, y + 1), fill="#909090")
    d.rectangle((900, 220, 1020, 340), fill="#c0c0c0")
    d.rectangle((420, 277, 680, 281), fill="#101010")
    d.polygon([(680, 268), (710, 279), (680, 290)], fill="#101010")
    font = ImageFont.truetype(str(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans-Bold.ttf"), 30)
    d.text((480, 200), "coating", fill="#000000", font=font)
    d.text((90, 420), "Gold cube", fill="#000000", font=font)
    buf = io.BytesIO()
    page.save(buf, "PNG")
    return np.asarray(page), buf.getvalue()


def test_a_drawing_comes_apart_into_objects_arrows_and_text():
    from app.imageedit import pieces

    page, png = _schematic()
    got = pieces.take_apart(png)
    kinds = [t.kind for _, t in got["pieces"]]
    assert (kinds.count("object"), kinds.count("text"), len(got["arrows"]), got["scenes"]) == (2, 2, 1, 2)
    arrow = got["arrows"][0]
    assert (arrow.start, arrow.scene, arrow.both) == (0, 1, False) and arrow.tip[0] > 700 and 15 < arrow.head < 45 and 3 <= arrow.width <= 6
    words = {t.caption: t for _, t in got["pieces"] if t.kind == "text"}
    assert (words[True].scene, words[False].scene) == (0, 1) and words[True].bold  # 이름은 물체에, 설명은 화살표가 가는 장면에
    # 다시 얹으면 화살표 말고는 원래 픽셀 그대로
    again = Image.new("RGB", (1200, 600), "#ffffff")
    for piece, t in got["pieces"]:
        cut = Image.open(io.BytesIO(piece))
        again.paste(cut, t.box[:2], cut)
    diff = np.abs(np.asarray(again).astype(int) - page).max(axis=2)
    diff[260:300, 410:720] = 0
    assert diff.max() <= 255 - pieces.INK
    rng = np.random.default_rng(1)
    assert pieces.find(rng.integers(0, 200, (300, 300, 3), dtype=np.uint8)) == ([], [], 0)  # 바탕이 꽉 찬 사진


def test_a_correction_on_one_element_leaves_the_others():
    base = np.full((60, 120, 4), 255, np.uint8)
    photo = Image.new("RGBA", (20, 20), (200, 100, 50, 255))
    buf = io.BytesIO()
    photo.save(buf, "PNG")
    tone = {"brightness": -40}
    box = {"kind": "rect", "y": 10, "w": 20, "h": 20, "color": "#000000", "width": 0, "fill": "#c86432"}
    image = {"kind": "image", "src": "0" * 64, "y": 35, "w": 20, "h": 20}
    layers = [{**box, "x": 10, "adjust": tone}, {**box, "x": 60}, {**image, "x": 10, "adjust": tone}, {**image, "x": 60}]
    out = render.flatten(base, {"layers": layers, "dpi": 100}, lambda _: buf.getvalue())
    want = pixels.tone_lut(-40, 0)[[200, 100, 50]].tolist()
    assert out[20, 20, :3].tolist() == want and out[45, 20, :3].tolist() == want
    assert out[20, 70, :3].tolist() == [200, 100, 50] and out[45, 70, :3].tolist() == [200, 100, 50]
    assert out[5, 5, :3].tolist() == [255, 255, 255]  # 종이는 그대로
    assert pixels.tone_color("#c86432", tone) == "#" + "".join(f"{v:02x}" for v in want)


def test_a_photo_with_several_panels_is_cut_at_the_white_gaps():
    import io as _io

    import numpy as _np
    from PIL import Image as _Image

    from app.imageedit import panels

    page = _np.full((600, 900, 3), 255, _np.uint8)
    page[20:280, 20:420] = 60      # a
    page[20:280, 460:880] = 90     # b
    page[320:580, 20:880:2] = 120  # c: 줄무늬라도 한 칸
    page[290:300, 30:40] = 0       # a 아래 작은 글자
    buf = _io.BytesIO()
    _Image.fromarray(page).save(buf, "PNG")
    cut = panels.split(buf.getvalue())
    assert len(cut) == 3
    for png, (x0, y0, x1, y1) in cut:
        assert _np.array_equal(_np.asarray(_Image.open(_io.BytesIO(png)).convert("RGB")), page[y0:y1, x0:x1])  # 픽셀 그대로
    covered = _np.zeros(page.shape[:2], int)
    for _, (x0, y0, x1, y1) in cut:
        covered[y0:y1, x0:x1] += 1
    assert covered.max() == 1 and covered[(page < 244).any(axis=2)].min() == 1  # 겹치지 않고, 빠진 잉크가 없다
    assert panels.find(page[20:280, 20:420]) == []
