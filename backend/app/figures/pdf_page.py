"""PDF 그림 → PNG(첫 쪽, 300 dpi). 그림 편집기가 PDF 그림을 열 수 있게. 원본 PDF 는 그대로 보관한다.

PDF 를 그리는 데 pypdfium2(무료, Apache-2.0 / BSD-3)를 쓴다. 설치되어 있지 않으면 PdfUnsupported.
"""

import io
from pathlib import Path

from app.pdfium import one_at_a_time

DPI = 300
MAX_SIDE = 6000  # 큰 판형 PDF 가 너무 큰 그림이 되지 않게


class PdfUnsupported(RuntimeError):
    """PDF 를 그림으로 바꿀 라이브러리가 없음."""


class PdfInvalid(ValueError):
    """PDF 를 열 수 없거나 쪽이 없음."""


def is_pdf(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(5) == b"%PDF-"


@one_at_a_time
def first_page_png(path: Path) -> tuple[bytes, int, int]:
    """첫 쪽을 흰 바탕 PNG 로(긴 변 MAX_SIDE 이하). (PNG 바이트, 가로, 세로)."""
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise PdfUnsupported("pypdfium2 is not installed") from exc
    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception as exc:  # noqa: BLE001
        raise PdfInvalid(str(exc)) from exc
    try:
        if len(pdf) == 0:
            raise PdfInvalid("no pages")
        page = pdf[0]
        width_pt, height_pt = page.get_size()
        scale = min(DPI / 72, MAX_SIDE / max(width_pt, height_pt, 1))
        image = page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil().convert("RGB")
    finally:
        pdf.close()
    buf = io.BytesIO()
    image.save(buf, format="PNG", dpi=(DPI, DPI))
    return buf.getvalue(), image.width, image.height
