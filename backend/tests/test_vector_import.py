"""논문 그림 가져오기: PDF · SVG 의 선 · 도형 · 글자가 그림 한 장이 아니라 고칠 수 있는 레이어로 들어오는지."""

import io

import pytest
from helpers import make_project

from app.imageedit import pathdata
from app.imageedit.schemas import ImageEditSpec
from app.vectorimport import svg
from app.vectorimport.shapes import Matrix
from app.vectorimport.simplify import recognize


def _chart_pdf() -> bytes:
    from matplotlib.figure import Figure

    fig = Figure(figsize=(4, 3))
    ax = fig.add_subplot(111)
    ax.plot([0, 1, 2, 3], [0, 1, 0, 1], "o-", color="#1f77b4")
    ax.bar([1, 2], [0.5, 0.8], color="#ff7f0e")
    ax.set_xlabel("time (s)")
    ax.set_title("Fig. 2a")
    buf = io.BytesIO()
    fig.savefig(buf, format="pdf")
    return buf.getvalue()


SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 200 100" width="200" height="100">
<defs><linearGradient id="g"><stop offset="0" stop-color="#123456"/></linearGradient><circle id="dot" r="2"/></defs>
<rect width="200" height="100" fill="white"/>
<rect x="10" y="10" width="50" height="30" fill="url(#g)" stroke="red" stroke-width="2"/>
<g transform="translate(100 50) scale(2)"><circle r="10" style="fill:none;stroke:rgb(0,128,255)"/></g>
<path d="M10 90 q 20 -40 40 0 t 40 0 a 10 10 0 1 1 20 0 h 10 v -10 z" fill="none" stroke="black" stroke-dasharray="4 2"/>
<use xlink:href="#dot" x="150" y="80" fill="#00ff00"/>
<text x="150" y="20" font-size="12" font-weight="bold" font-family="Times New Roman">Hi <tspan>there</tspan></text>
</svg>"""


def test_matrix_order_matches_svg():
    m = Matrix(e=10).then(Matrix(a=2, d=2))  # 먼저 10 옮기고 2배
    assert m.apply(1, 1) == (22, 2)


def test_svg_shapes_become_layers():
    got = svg.extract(SVG)
    assert (got.width, got.height) == (1600, 800)  # 긴 변 1600 으로 8배
    assert got.background == "#ffffff"  # 전체 흰 네모는 레이어가 아니라 바탕
    kinds = [layer["kind"] for layer in got.layers]
    assert kinds == ["path", "path", "path", "path", "text"]
    rect, circle, curve, dot, text = got.layers
    assert rect["fill"] == "#123456" and rect["color"] == "#ff0000" and rect["width"] == 16
    assert rect["d"].startswith("M80 80 L480 80")
    assert circle["fill"] is None and circle["color"] == "#0080ff" and circle["width"] == 16  # 2배 × 8배
    assert curve["dash"] is True and "C" in curve["d"]
    assert dot["fill"] == "#00ff00"
    assert text["text"] == "Hi there" and text["bold"] and text["font"] == "serif" and text["size"] == 96
    ImageEditSpec.model_validate({"layers": got.layers})  # 편집 문서 규격에 맞음


def test_svg_with_entities_is_refused():
    with pytest.raises(svg.SvgInvalid):
        svg.extract(b'<?xml version="1.0"?><!DOCTYPE s [<!ENTITY a "x">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>')


def _path(i: str, d: str, color="#000000", width=4.0, fill=None, **extra) -> dict:
    return {"id": i, "name": "", "visible": True, "locked": False, "kind": "path", "d": d, "color": color, "width": width, "fill": fill,
            "opacity": 1, "dash": False, **extra}


def test_lines_and_arrows_are_recognized():
    head = "M100 90 L120 100 L100 110 Z"
    (arrow,) = recognize([_path("a", "M10 100 L102 100"), _path("b", head, fill="#000000", width=0.0)])
    assert arrow["kind"] == "arrow" and (arrow["x1"], arrow["y1"], arrow["x2"], arrow["y2"]) == (10, 100, 120, 100)
    assert arrow["head"] == 20 and arrow["both"] is False and "d" not in arrow
    # 끝점이 뒤집힌 선도 촉이 있는 쪽이 (x2, y2), 일직선 곡선도 곧은 선
    (back,) = recognize([_path("a", "M102 100 C80 100 40 100 10 100"), _path("b", head, fill="#000000", width=0.0)])
    assert (back["x1"], back["x2"]) == (10, 120)
    (both,) = recognize([_path("a", "M10 100 L102 100"), _path("b", head, fill="#000000", width=0.0), _path("c", "M12 90 L-8 100 L12 110 Z", fill="#000000", width=0.0)])
    assert both["both"] is True and (both["x1"], both["x2"]) == (-8, 120)
    # 굽은 화살표는 모양을 지키고 묶는다
    curved = recognize([_path("a", "M10 10 C10 60 40 100 100 100"), _path("b", head, fill="#000000", width=0.0)])
    assert [layer["kind"] for layer in curved] == ["path", "path"] and curved[0]["group"] == curved[1]["group"] == "g-a"
    # 화살촉이 아닌 것: 다른 색, 멀리 있는 세모, 선 위의 동그란 점 · 네모 / 꺾은선은 그대로
    for other in (_path("b", head, fill="#ff0000", width=0.0, color="#ff0000"), _path("b", "M300 90 L320 100 L300 110 Z", fill="#000000", width=0.0),
                  _path("b", "M92 90 L112 90 L112 110 L92 110 Z", fill="#000000", width=0.0)):
        assert [layer["kind"] for layer in recognize([_path("a", "M10 100 L102 100"), other])] == ["line", "path"]
    assert recognize([_path("a", "M0 0 L10 0 L20 10")])[0]["kind"] == "path"
    ImageEditSpec.model_validate({"layers": [arrow, *(layer | {"id": f"z{n}"} for n, layer in enumerate(curved))]})


def test_path_data_rules():
    assert pathdata.parse("M0 0 L1 1 2 2 C1 1 2 2 3 3 Z") == [("M", [0, 0]), ("L", [1, 1]), ("L", [2, 2]), ("C", [1, 1, 2, 2, 3, 3]), ("Z", [])]
    assert pathdata.parse("M0 0 1 1")[1] == ("L", [1, 1])  # M 뒤 숫자는 선
    for bad in ("L0 0", "M0", "M0 0 C1 1", "M0 0 Z1"):
        with pytest.raises(ValueError):
            pathdata.parse(bad)
    with pytest.raises(ValueError):
        ImageEditSpec.model_validate({"layers": [{"id": "p", "kind": "path", "d": "M0 0 L<script>"}]})


@pytest.mark.asyncio
async def test_pdf_figure_imports_as_editable_layers(client):
    pytest.importorskip("pypdfium2")
    project = await make_project(client, "Vector PDF")
    res = await client.post(f"/projects/{project['id']}/vector-sources", files={"file": ("fig.pdf", _chart_pdf())})
    assert res.status_code == 201, res.text
    source = res.json()
    assert source["kind"] == "pdf" and source["pages"] == [{"width": 288.0, "height": 216.0}]
    preview = await client.get(f"/projects/{project['id']}/vector-sources/{source['sha256']}/pages/0.png")
    assert preview.status_code == 200 and preview.content[:4] == b"\x89PNG"

    res = await client.post(f"/projects/{project['id']}/vector-sources/{source['sha256']}/import", json={"name": "Fig 2a"})
    assert res.status_code == 201, res.text
    out = res.json()
    layers = out["doc"]["spec"]["layers"]
    texts = {layer["text"].strip() for layer in layers if layer["kind"] == "text"}
    assert {"time (s)", "Fig. 2a"} <= texts
    paths = [layer for layer in layers if layer["kind"] == "path"]
    assert any(layer["fill"] == "#ff7f0e" for layer in paths)  # 막대
    assert any(layer["color"] == "#1f77b4" and layer["fill"] is None for layer in paths)  # 꺾은선
    assert out["doc"]["spec"]["content"] == "illustration" and out["shapes"] == len([layer for layer in layers if layer["kind"] != "text"])
    assert any(layer["kind"] == "line" for layer in layers)  # 축 테두리는 끝을 잡아 옮길 수 있는 선

    # 영역만: 위쪽 20% 에는 제목만
    res = await client.post(f"/projects/{project['id']}/vector-sources/{source['sha256']}/import",
                            json={"name": "title", "region": {"x": 0, "y": 0, "w": 1, "h": 0.2}})
    top = {layer["text"] for layer in res.json()["doc"]["spec"]["layers"] if layer["kind"] == "text"}
    assert "Fig. 2a" in top and "time (s)" not in top

    # 내보내기(패스 · 글자 회전 포함)도 된다
    doc_id = out["doc"]["id"]
    for fmt in ("png", "svg", "pdf"):
        exported = await client.get(f"/image-docs/{doc_id}/export", params={"format": fmt})
        assert exported.status_code == 200, (fmt, exported.text)


@pytest.mark.asyncio
async def test_vector_source_rejects_other_files(client):
    project = await make_project(client, "Vector bad")
    res = await client.post(f"/projects/{project['id']}/vector-sources", files={"file": ("a.txt", b"hello")})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "vector_source_invalid"
    res = await client.post(f"/projects/{project['id']}/vector-sources/{'0' * 64}/import", json={"name": "x"})
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_svg_import_creates_doc(client):
    project = await make_project(client, "Vector SVG")
    res = await client.post(f"/projects/{project['id']}/vector-sources", files={"file": ("fig.svg", SVG)})
    assert res.status_code == 201 and res.json()["kind"] == "svg"
    res = await client.post(f"/projects/{project['id']}/vector-sources/{res.json()['sha256']}/import", json={"name": "svg"})
    assert res.status_code == 201, res.text
    assert res.json()["shapes"] == 4 and res.json()["texts"] == 1


def test_groups_and_links_are_kept_and_named_from():
    spec = ImageEditSpec.model_validate({
        "layers": [{"id": "a", "kind": "rect", "x": 0, "y": 0, "w": 10, "h": 10, "group": "g1"},
                   {"id": "b", "kind": "arrow", "x1": 20, "y1": 5, "x2": 10, "y2": 5, "group": "g1"}],
        "links": [{"id": "k", "from": "b", "to": "a", "end": "end", "fx": 1, "fy": 0.5, "mode": "stay"}],
    }).model_dump()
    assert spec["links"][0]["from"] == "b" and spec["layers"][0]["group"] == "g1"
    with pytest.raises(ValueError):
        ImageEditSpec.model_validate({"links": [{"id": "k", "from": "b", "to": "a", "mode": "glue"}]})
