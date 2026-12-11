"""PDF 그림 열기: 첫 쪽을 300 dpi PNG 로 그려 그림으로 쓰고, 라이브러리가 없으면 알아듣게 거절."""

import io

import pytest
from helpers import make_project

from app.figures import pdf_page


def _pdf(width_in: float = 2.0, height_in: float = 1.0) -> bytes:
    from matplotlib.figure import Figure

    fig = Figure(figsize=(width_in, height_in))
    fig.add_subplot(111).plot([0, 1], [0, 1])
    buf = io.BytesIO()
    fig.savefig(buf, format="pdf")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_pdf_without_library_is_refused_clearly(client, monkeypatch):
    def missing(_path):
        raise pdf_page.PdfUnsupported("pypdfium2 is not installed")

    monkeypatch.setattr(pdf_page, "first_page_png", missing)
    project = await make_project(client, "PDF figure")
    res = await client.post(f"/projects/{project['id']}/figure-assets", files={"file": ("plot.pdf", _pdf())})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "figure_pdf_unsupported"


@pytest.mark.asyncio
async def test_pdf_first_page_becomes_png(client):
    pytest.importorskip("pypdfium2")
    project = await make_project(client, "PDF figure ok")
    res = await client.post(f"/projects/{project['id']}/figure-assets", files={"file": ("plot.pdf", _pdf())})
    assert res.status_code == 201, res.text
    asset = res.json()
    assert asset["filename"] == "plot.png" and asset["width"] == 600 and asset["height"] == 300  # 2 × 1 인치 × 300 dpi


@pytest.mark.asyncio
async def test_broken_pdf_is_invalid(client):
    pytest.importorskip("pypdfium2")
    project = await make_project(client, "PDF broken")
    res = await client.post(f"/projects/{project['id']}/figure-assets", files={"file": ("x.pdf", b"%PDF-1.4 broken")})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "figure_image_invalid"
