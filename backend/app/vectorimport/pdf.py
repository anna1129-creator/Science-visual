"""PDF 쪽에서 선 · 도형 · 글자 · 사진을 꺼내 편집기 레이어로(pypdfium2 의 PDFium 함수를 직접 부름).

- 패스: 점(M · L · C · Z) · 선 색 · 굵기 · 칠 색 · 점선 · 투명도. 겹친 양식(Form XObject) 안까지 내려가며 변환을 곱한다.
- 글자: 글자 · 크기 · 색 · 회전 · 글꼴(세리프 · 굵게 · 기울임). 보이지 않는 글자(스캔 PDF 의 OCR 층)는 버린다.
- 사진: 바탕 그림에 붙인다(픽셀이라 모양으로 고칠 수 없다).
"""

import ctypes
import io
from math import atan2, degrees, hypot
from pathlib import Path

from app.vectorimport.shapes import Collected, Collector, Matrix, PathBuilder, font_key, hex_color

TARGET_LONG = 1600  # 작은 그림도 긴 변이 이 픽셀 이상이 되게
MAX_LONG = 6000
ASCENT = 0.9  # 글자 줄 위 끝 = 기준선 - 0.9 × 크기(편집기는 글자의 왼쪽 위를 기준점으로 씀)


class PdfUnsupported(RuntimeError):
    """pypdfium2 가 없음."""


class PdfInvalid(ValueError):
    """PDF 를 열 수 없거나 그 쪽이 없음."""


def _lib():
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
    except ImportError as exc:
        raise PdfUnsupported("pypdfium2 is not installed") from exc
    return pdfium, raw


def _open(path: Path):
    pdfium, _ = _lib()
    try:
        return pdfium.PdfDocument(str(path))
    except Exception as exc:  # noqa: BLE001
        raise PdfInvalid(str(exc)) from exc


def _box(page) -> tuple[float, float, float, float]:
    """보이는 쪽 상자(왼, 아래, 오른, 위)."""
    left, bottom, right, top = page.get_cropbox()
    return left, bottom, right, top


def pages(path: Path) -> list[dict]:
    """쪽마다 크기(포인트)."""
    pdf = _open(path)
    try:
        out = []
        for i in range(len(pdf)):
            page = pdf[i]
            left, bottom, right, top = _box(page)
            out.append({"width": round(right - left, 2), "height": round(top - bottom, 2)})
        if not out:
            raise PdfInvalid("no pages")
        return out
    finally:
        pdf.close()


def preview_png(path: Path, index: int, long_side: int = 1400) -> bytes:
    """쪽 미리 보기(영역 고르기용). 쪽 회전은 무시한다(꺼내는 좌표와 맞추려고)."""
    pdf = _open(path)
    try:
        if not 0 <= index < len(pdf):
            raise PdfInvalid("page out of range")
        page = pdf[index]
        page.set_rotation(0)
        left, bottom, right, top = _box(page)
        scale = long_side / max(right - left, top - bottom, 1)
        image = page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil().convert("RGB")
    finally:
        pdf.close()
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _matrix(raw, obj) -> Matrix:
    m = raw.FS_MATRIX()
    if not raw.FPDFPageObj_GetMatrix(obj, m):
        return Matrix()
    return Matrix(m.a, m.b, m.c, m.d, m.e, m.f)


def _color(raw, getter, obj) -> tuple[str, float] | None:
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    if not getter(obj, r, g, b, a):
        return None
    return hex_color(r.value, g.value, b.value), a.value / 255


def _text(raw, obj, textpage) -> str:
    n = raw.FPDFTextObj_GetText(obj, textpage, None, 0)
    if n <= 2:
        return ""
    buf = (ctypes.c_ushort * (n // 2 + 1))()
    raw.FPDFTextObj_GetText(obj, textpage, buf, n)
    return bytes(buf)[: n - 2].decode("utf-16-le", errors="replace")


def _font(raw, obj) -> tuple[str, bool, bool]:
    font = raw.FPDFTextObj_GetFont(obj)
    if not font:
        return "sans", False, False
    n = raw.FPDFFont_GetBaseFontName(font, None, 0)
    name = ""
    if n > 1:
        buf = ctypes.create_string_buffer(n)
        raw.FPDFFont_GetBaseFontName(font, buf, n)
        name = buf.value.decode("latin-1", errors="replace")
    key, bold, italic = font_key(name)
    try:
        bold = bold or raw.FPDFFont_GetWeight(font) >= 600
        angle = ctypes.c_int()
        if raw.FPDFFont_GetItalicAngle(font, angle):
            italic = italic or angle.value != 0
    except Exception:  # noqa: BLE001 — 오래된 PDFium
        pass
    return key, bold, italic


def _path(raw, obj, m: Matrix, col: Collector) -> None:
    fill_mode, stroke_on = ctypes.c_int(), ctypes.c_int()
    raw.FPDFPath_GetDrawMode(obj, fill_mode, stroke_on)
    fill = _color(raw, raw.FPDFPageObj_GetFillColor, obj) if fill_mode.value else None
    stroke = _color(raw, raw.FPDFPageObj_GetStrokeColor, obj) if stroke_on.value else None
    width = ctypes.c_float()
    raw.FPDFPageObj_GetStrokeWidth(obj, width)
    pb = PathBuilder()
    n = raw.FPDFPath_CountSegments(obj)
    pending: list[tuple[float, float]] = []
    for i in range(n):
        seg = raw.FPDFPath_GetPathSegment(obj, i)
        x, y = ctypes.c_float(), ctypes.c_float()
        raw.FPDFPathSegment_GetPoint(seg, x, y)
        p = m.apply(x.value, y.value)
        kind = raw.FPDFPathSegment_GetType(seg)
        if kind == raw.FPDF_SEGMENT_MOVETO:
            pb.move(p)
        elif kind == raw.FPDF_SEGMENT_LINETO:
            pb.line(p)
        elif kind == raw.FPDF_SEGMENT_BEZIERTO:
            pending.append(p)
            if len(pending) == 3:
                pb.curve(*pending)
                pending = []
        if raw.FPDFPathSegment_GetClose(seg):
            pb.close()
    opacity = max(fill[1] if fill else 0, stroke[1] if stroke else 0)
    # 굵기 0 선은 PDF 에서 "가장 얇은 선"(1 장치 픽셀)
    w = max(width.value * m.scale(), 1.0) if stroke else 0.0
    dash = raw.FPDFPageObj_GetDashCount(obj) > 0 if stroke else False
    col.path(pb, stroke[0] if stroke else None, w, fill[0] if fill else None, opacity, dash)


def _image(pdfium, raw, obj, m: Matrix, col: Collector) -> None:
    corners = [m.apply(x, y) for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))]
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    box = (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    bitmap = raw.FPDFImageObj_GetBitmap(obj)
    if not bitmap:
        col.out.skipped += 1
        return
    try:
        from PIL import Image

        image = pdfium.PdfBitmap.from_raw(bitmap).to_pil()
        if image.width * image.height > 40_000_000:
            image = image.resize((max(1, round(box[2])), max(1, round(box[3]))))
        if abs(m.b) + abs(m.c) > 0.05 * (abs(m.a) + abs(m.d)):
            image = image.rotate(-degrees(atan2(m.b, m.a)), expand=True, fillcolor=None)
        else:
            if m.a < 0:
                image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            if m.d > 0:  # 쪽 좌표는 위가 +y, 화면은 아래가 +y: 정상이면 d < 0
                image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        col.image(image, box)
    except Exception:  # noqa: BLE001
        col.out.skipped += 1


def _walk(pdfium, raw, obj, parent: Matrix, col: Collector, textpage, depth: int) -> None:
    kind = raw.FPDFPageObj_GetType(obj)
    m = _matrix(raw, obj).then(parent)
    if kind == raw.FPDF_PAGEOBJ_FORM:
        if depth > 12:
            return
        for i in range(raw.FPDFFormObj_CountObjects(obj)):
            _walk(pdfium, raw, raw.FPDFFormObj_GetObject(obj, i), m, col, textpage, depth + 1)
    elif kind == raw.FPDF_PAGEOBJ_PATH:
        _path(raw, obj, m, col)
    elif kind == raw.FPDF_PAGEOBJ_TEXT:
        if raw.FPDFTextObj_GetTextRenderMode(obj) == raw.FPDF_TEXTRENDERMODE_INVISIBLE:
            return
        text = _text(raw, obj, textpage)
        fs = ctypes.c_float()
        raw.FPDFTextObj_GetFontSize(obj, fs)
        origin = m.apply(0, 0)
        size = fs.value * hypot(m.c, m.d)
        if size <= 0:
            return
        rotation = degrees(atan2(m.b, m.a))
        rotation = 0.0 if abs(rotation) < 0.5 else rotation
        ux, uy = m.c / hypot(m.c, m.d), m.d / hypot(m.c, m.d)  # 글자 위쪽 방향(화면)
        x, y = origin[0] + ux * ASCENT * size, origin[1] + uy * ASCENT * size
        color = _color(raw, raw.FPDFPageObj_GetFillColor, obj) or ("#000000", 1.0)
        font, bold, italic = _font(raw, obj)
        advance = len(text) * 0.5 * size
        if depth == 0 and rotation == 0:
            l, b, r, t = ctypes.c_float(), ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
            if raw.FPDFPageObj_GetBounds(obj, l, b, r, t):
                advance = (r.value - l.value) * hypot(parent.a, parent.b)
        col.text(text, x, y, size, color[0], rotation, color[1], font, bold, italic, advance)
    elif kind == raw.FPDF_PAGEOBJ_IMAGE:
        _image(pdfium, raw, obj, m, col)
    else:
        col.out.skipped += 1  # 그러데이션(shading) 등


def extract(path: Path, index: int, region: tuple[float, float, float, float] | None = None) -> Collected:
    """index 쪽(0부터)의 모양. region 은 쪽 왼쪽 위 기준 비율 (x, y, w, h), 없으면 쪽 전체."""
    pdfium, raw = _lib()
    pdf = _open(path)
    try:
        if not 0 <= index < len(pdf):
            raise PdfInvalid("page out of range")
        page = pdf[index]
        left, bottom, right, top = _box(page)
        pw, ph = right - left, top - bottom
        rx, ry, rw, rh = region or (0, 0, 1, 1)
        rx, ry = rx * pw, ry * ph
        rw, rh = max(rw * pw, 1), max(rh * ph, 1)
        long = max(rw, rh)
        s = min(max(300 / 72, TARGET_LONG / long), MAX_LONG / long)
        dpi = max(72, min(1200, round(72 * s)))
        to_px = Matrix(s, 0, 0, -s, -(left + rx) * s, (top - ry) * s)
        col = Collector(rw * s, rh * s, dpi)
        textpage = page.get_textpage()
        try:
            for i in range(raw.FPDFPage_CountObjects(page.raw)):
                _walk(pdfium, raw, raw.FPDFPage_GetObject(page.raw, i), to_px, col, textpage.raw, 0)
        finally:
            textpage.close()
        return col.finish()
    finally:
        pdf.close()
