"""PDF 가져오기가 원본과 같은지: 투명도 · 구멍 · 자르기 · 사진 순서 · 멀리 떨어진 낱말 · 점이 아주 많은 그림."""

import io

import numpy as np
import pytest
from helpers import make_project
from PIL import Image

from app.imageedit import render
from app.imageedit.schemas import ImageEditSpec
from app.vectorimport.pdftext import Char, pieces, plain, solve_ligatures
from app.vectorimport.shapes import base_png, font_key
from app.vectorimport.winding import clip_lines, clip_polygon, orient

pytest.importorskip("pypdfium2")
from app.vectorimport import pdf  # noqa: E402


def make_pdf(path, content: str, size: tuple[int, int] = (200, 100)):
    """한 쪽(기본 200 × 100 pt) PDF 를 손으로 쓴다. /G 는 투명도 0.5, /Im 은 빨강 · 파랑 2 × 1 사진, /F 는 Helvetica."""
    image = bytes([255, 0, 0, 0, 0, 255])
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]" % size + b"/Contents 4 0 R/Resources<</Font<</F 5 0 R>>/ExtGState<</G<</ca .5/CA .5>>>>/XObject<</Im 6 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(content), content.encode()),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
               b"<</Type/XObject/Subtype/Image/Width 2/Height 1/BitsPerComponent 8/ColorSpace/DeviceRGB/Length %d>>stream\n%s\nendstream" % (len(image), image)]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.5\n")
    for n, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (n, body))
    start = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets))
    out.write(b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start))
    path.write_bytes(out.getvalue())
    return path


def redraw(got, tmp_path) -> tuple[np.ndarray, list[dict]]:
    """가져온 것을 다시 그린 픽셀(RGB)."""
    store = {}
    for n, layer in enumerate(la for la in got.layers if la["kind"] == "image"):
        layer["src"] = f"{n:064d}"
        store[layer["src"]] = layer.pop("png")
    base = tmp_path / "base.png"
    base.write_bytes(base_png(got))
    spec = ImageEditSpec.model_validate({"layers": got.layers, "dpi": got.dpi}).model_dump()
    return np.asarray(Image.open(io.BytesIO(render.export(base, spec, "png", store.__getitem__))).convert("RGB")).astype(int), spec["layers"]


def test_opacity_holes_and_order(tmp_path):
    # 파란 네모 위에 절반 비치는 빨간 네모, 짝홀 규칙으로 구멍 난 초록 네모, 그 위에 사진, 사진 위에 검은 네모
    source = make_pdf(tmp_path / "a.pdf", "0 0 1 rg 10 10 40 80 re f /G gs 1 0 0 rg 30 10 40 80 re f "
                                          "q 0 1 0 rg 80 10 40 80 re 90 20 20 60 re f* Q")
    got = pdf.extract(source, 0)
    pixels, layers = redraw(got, tmp_path)
    s = got.width / 200
    at = lambda x, y: pixels[int(y * s), int(x * s)]  # noqa: E731
    assert [layer["opacity"] for layer in layers] == [1, pytest.approx(0.5, abs=0.01), pytest.approx(0.5, abs=0.01)]
    assert np.abs(at(40, 50) - [128, 0, 127]).max() <= 3  # 겹친 곳은 보라
    assert np.abs(at(60, 50) - [255, 127, 127]).max() <= 3
    assert np.abs(at(85, 50) - [127, 255, 127]).max() <= 3 and (at(100, 50) == 255).all()  # 구멍은 하얗게
    original = np.asarray(pdf.render_region(__import__("pypdfium2").PdfDocument(source)[0], (0, 0, 1, 1), got.width)).astype(int)
    assert (np.abs(original - pixels).max(axis=2) > 40).mean() < 0.005


def test_photos_keep_their_place_in_the_stack(tmp_path):
    source = make_pdf(tmp_path / "a.pdf", "0.8 g 0 0 100 100 re f q 60 0 0 40 20 30 cm /Im Do Q 0 g 30 45 10 10 re f")
    got = pdf.extract(source, 0)
    assert [layer["kind"] for layer in got.layers] == ["path", "image", "path"] and not got.images
    pixels, layers = redraw(got, tmp_path)
    s = got.width / 200
    assert layers[1]["role"] == "photo" and abs(layers[1]["w"] - 60 * s) <= 3
    assert (pixels[int(60 * s), int(25 * s)] == [255, 0, 0]).all() and (pixels[int(60 * s), int(75 * s)] == [0, 0, 255]).all()
    assert (pixels[int(50 * s), int(35 * s)] == 0).all()  # 사진 위의 검은 네모


def test_clipped_lines_and_hidden_shapes(tmp_path):
    source = make_pdf(tmp_path / "a.pdf", "q 50 20 100 60 re W n 2 w 0 50 m 200 50 l S 1 0 0 rg 0 0 30 10 re f 0 1 0 rg 140 60 40 40 re f Q")
    got = pdf.extract(source, 0)
    s = got.width / 200
    assert [layer["kind"] for layer in got.layers] == ["line", "path"]  # 자르기 영역 밖의 빨간 네모는 없음
    assert got.layers[0]["x1"] == pytest.approx(50 * s, abs=1) and got.layers[0]["x2"] == pytest.approx(150 * s, abs=1)
    pixels, _ = redraw(got, tmp_path)
    assert (pixels[int(30 * s), int(145 * s)] == [0, 255, 0]).all() and (pixels[int(30 * s), int(160 * s)] == 255).all()


def test_far_words_in_one_text_are_separate(tmp_path):
    source = make_pdf(tmp_path / "a.pdf", "BT /F 10 Tf 20 50 Td [(Encoder) -4000 (Decoder)] TJ ET")
    layers = pdf.extract(source, 0).layers
    s = 1600 / 200
    assert [layer["text"] for layer in layers] == ["Encoder", "Decoder"] and layers[0]["font"] == "arial"
    assert layers[1]["x"] - layers[0]["x"] > 60 * s


def test_thousands_of_points_stay_in_the_picture(tmp_path):
    rng = np.random.default_rng(1)
    dots = " ".join(f"{r:.2f} {g:.2f} 0.5 rg {10 + x * 80:.2f} {10 + y * 80:.2f} 1 1 re f" for x, y, r, g in rng.random((5000, 4)))
    source = make_pdf(tmp_path / "a.pdf", f"0 g 110 10 80 80 re f {dots} BT /F 10 Tf 20 2 Td (tSNE 1) Tj ET")
    got = pdf.extract(source, 0)
    assert got.truncated == 0 and got.points == 5000
    kinds = [(layer["kind"], layer.get("role")) for layer in got.layers]
    assert kinds == [("path", None), ("image", "points"), ("text", None)]
    pixels, _ = redraw(got, tmp_path)
    original = np.asarray(pdf.render_region(__import__("pypdfium2").PdfDocument(source)[0], (0, 0, 1, 1), got.width)).astype(int)
    left = slice(0, got.width // 2)
    assert (np.abs(original[:, left] - pixels[:, left]).max(axis=2) > 60).mean() < 0.03


def test_unknown_characters_are_never_guessed():
    def chars(text: str, *unknown: int) -> list[Char]:
        return [Char("" if i in unknown else c, i * 5.0, 0, (0, 0, 1, 1), i in unknown) for i, c in enumerate(text)]

    word = chars("con?dence", 3)
    solve_ligatures(word, {"confidence"})
    assert "".join(c.text for c in word) == "confidence" and not word[3].unknown
    other = chars("a ? b", 2)
    solve_ligatures(other, {"confidence"})
    assert [p.unknown for p in pieces(other, 10, (1, 0))] == [False, True, False]
    assert plain("\U0001d70b") == ("π", True) and plain("ab") == ("ab", False)


def test_font_names():
    assert font_key("HelveticaNeueLTStd-Roman")[0] == "arial" and font_key("ABCDEF+TimesNewRomanPS-BoldMT") == ("serif", True, False)
    assert font_key("DejaVuSans-Oblique") == ("sans", False, True) and font_key("Harding", serif_flag=True)[0] == "serif"


def test_paths_are_oriented_and_cut():
    square = [("M", [(0, 0)]), ("L", [(10, 0)]), ("L", [(10, 10)]), ("L", [(0, 10)]), ("Z", [])]
    back = [("M", [(0, 0)]), ("L", [(0, 10)]), ("L", [(10, 10)]), ("L", [(10, 0)]), ("Z", [])]
    assert orient(back, False)[1][1] == orient(square, False)[1][1] or orient(back, False)[0] == ("M", [(10, 0)])
    assert clip_lines([("M", [(0, 5)]), ("L", [(20, 5)])], (5, 0, 10, 10)) == [("M", [(5, 5)]), ("L", [(10, 5)])]
    xs = [p[0][0] for c, p in clip_polygon(square, (5, 0, 20, 20)) if p]
    assert min(xs) == 5 and max(xs) == 10


@pytest.mark.asyncio
async def test_import_keeps_pictures_and_origin(client, tmp_path):
    project = await make_project(client, "Pictures")
    source = make_pdf(tmp_path / "a.pdf", "q 60 0 0 40 20 30 cm /Im Do Q 0 g 100 45 10 10 re f")
    up = (await client.post(f"/projects/{project['id']}/vector-sources", files={"file": ("a.pdf", source.read_bytes())})).json()
    url = f"/projects/{project['id']}/vector-sources/{up['sha256']}"
    res = await client.post(f"{url}/import", json={"name": "a", "region": {"x": 0, "y": 0, "w": 0.6, "h": 1}})
    assert res.status_code == 201, res.text
    out = res.json()
    assert out["images"] == 1 and out["shapes"] == 1 and out["truncated"] == 0
    doc = out["doc"]
    assert doc["spec"]["origin"]["sha256"] == up["sha256"] and doc["spec"]["origin"]["region"] == [0, 0, 0.6, 1]
    picture = next(layer for layer in doc["spec"]["layers"] if layer["kind"] == "image")
    got = await client.get(f"/projects/{project['id']}/layer-images/{picture['src']}")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    for bad in ("0" * 64, up["sha256"]):  # 없는 것, PNG 가 아닌 것
        assert (await client.get(f"/projects/{project['id']}/layer-images/{bad}")).status_code == 404
    view = await client.get(f"{url}/region.png", params={"page": 0, "x": 0, "y": 0, "w": 0.6, "h": 1, "width": 600})
    assert view.status_code == 200 and Image.open(io.BytesIO(view.content)).size == (600, 500)

    # 돌리고 뒤집어도 네 형식으로 나온다. 왼쪽 빨강이 180도 돌리면 오른쪽으로
    for turn, flip in ((0, False), (180, False), (0, True), (30, False)):
        spec = doc["spec"] | {"layers": [layer | ({"rotation": turn, "flip_h": flip} if layer["kind"] == "image" else {}) for layer in doc["spec"]["layers"]]}
        assert (await client.put(f"/image-docs/{doc['id']}", json={"name": "a", "spec": spec})).status_code == 200
        png = await client.get(f"/image-docs/{doc['id']}/export", params={"format": "png"})
        pixel = Image.open(io.BytesIO(png.content)).convert("RGB").getpixel((round(picture["x"] + picture["w"] * 0.3), round(picture["y"] + picture["h"] / 2)))
        assert pixel == ((0, 0, 255) if turn == 180 or flip else (255, 0, 0))
        for fmt in ("svg", "pdf", "tiff"):
            res = await client.get(f"/image-docs/{doc['id']}/export", params={"format": fmt})
            assert res.status_code == 200, (fmt, res.text)
    spec["layers"][0]["src"] = "0" * 64
    await client.put(f"/image-docs/{doc['id']}", json={"name": "a", "spec": spec})
    res = await client.get(f"/image-docs/{doc['id']}/export")
    assert res.status_code == 422 and res.json()["detail"]["code"] == "layer_image_not_found"


@pytest.mark.asyncio
async def test_figures_are_found_by_their_captions(client, tmp_path):
    # 위: 그림과 축 이름, 아래: 설명 글. 본문에 나오는 "Fig. 9 shows" 는 그림 이름이 아니다
    source = make_pdf(tmp_path / "a.pdf", "1 w 100 500 300 250 re S 0 0 1 rg 150 520 80 120 re f BT /F 8 Tf 230 485 Td (Time) Tj ET "
                                          "BT /F 9 Tf 60 460 Td (Fig. 2 Growth of rods) Tj ET BT /F 9 Tf 60 440 Td (Fig. 9 shows the rest) Tj ET", (600, 800))
    (found,) = pdf.figures(source)
    assert found["label"] == "Fig. 2" and found["caption"] and found["page"] == 0
    assert found["x"] < 100 / 600 and found["x"] + found["w"] > 400 / 600
    assert found["y"] < 50 / 800 and (800 - 485) / 800 < found["y"] + found["h"] < (800 - 467) / 800  # 축 이름까지, 설명 글 앞까지
    project = await make_project(client, "Find")
    up = (await client.post(f"/projects/{project['id']}/vector-sources", files={"file": ("a.pdf", source.read_bytes())})).json()
    res = await client.get(f"/projects/{project['id']}/vector-sources/{up['sha256']}/figures")
    assert res.status_code == 200 and res.json() == [found]
    small = await client.get(f"/projects/{project['id']}/vector-sources/{up['sha256']}/pages/0.png", params={"size": 200})
    assert Image.open(io.BytesIO(small.content)).size == (150, 200)
