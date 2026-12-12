"""PDF 쪽에서 선 · 도형 · 글자 · 사진을 꺼내 편집기 레이어로(pypdfium2 의 PDFium 함수를 직접 부름).

- 패스: 점(M · L · C · Z) · 선 색 · 굵기 · 칠 색 · 점선. 겹친 양식(Form XObject) 안까지 내려가며 변환과 투명도를 곱한다.
- 자르기 영역: 밖에 있는 것은 버리고, 걸친 선 · 다각형은 잘라서, 그 밖은 그림 조각으로.
- 글자: 글자마다 실제 자리를 읽는다(pdftext.py). 보이지 않는 글자(스캔 PDF 의 OCR 층)는 버린다.
- 사진 · 그러데이션 · 점이 너무 많은 그림: 그 요소만 그린 그림 조각(투명 바탕)으로, 그린 순서 그대로(pdfraster.py).
"""

import ctypes
import io
from dataclasses import dataclass, field
from math import atan2, ceil, degrees, floor, hypot
from pathlib import Path

from app.pdfium import one_at_a_time
from app.vectorimport.findfigures import page_figures
from app.vectorimport.pdfraster import Isolated, clusters
from app.vectorimport.pdftext import font_of, pieces, plain, read_chars, solve_ligatures, words_of
from app.vectorimport.shapes import MAX_LAYERS, SMALL, Collected, Collector, Matrix, PathBuilder, hex_color
from app.vectorimport.winding import clip_lines, clip_polygon, flatten, inside, orient, split

TARGET_LONG = 1600  # 작은 그림도 긴 변이 이 픽셀 이상이 되게
MAX_LONG = 6000
DENSE = (400, 100, 20)  # 이어진 작은 모양이 이만큼 넘는 레이어가 되면 그림 한 장으로(너무 많으면 더 엄하게 다시)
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


@one_at_a_time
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


@one_at_a_time
def figures(path: Path) -> list[dict]:
    """논문에서 찾은 그림 자리(쪽 번호 · 이름 · 영역)."""
    _, raw = _lib()
    pdf = _open(path)
    try:
        out = []
        for i in range(min(len(pdf), 80)):
            page = pdf[i]
            page.set_rotation(0)
            out += [{"page": i, **f} for f in page_figures(raw, page, _box(page))]
            page.close()
        return out
    finally:
        pdf.close()


@one_at_a_time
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


@one_at_a_time
def region_png(path: Path, index: int, region: tuple[float, float, float, float], width: int) -> bytes:
    """원본 쪽의 영역만(가져온 그림과 나란히 볼 때)."""
    pdf = _open(path)
    try:
        if not 0 <= index < len(pdf):
            raise PdfInvalid("page out of range")
        image = render_region(pdf[index], region, width)
    finally:
        pdf.close()
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def render_region(page, region: tuple[float, float, float, float], width: int):
    page.set_rotation(0)
    left, bottom, right, top = _box(page)
    pw, ph = right - left, top - bottom
    scale = width / max(region[2] * pw, 1)
    image = page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil().convert("RGB")
    x, y = round(region[0] * pw * scale), round(region[1] * ph * scale)
    return image.crop((x, y, x + max(1, round(region[2] * pw * scale)), y + max(1, round(region[3] * ph * scale))))


def _matrix(raw, obj) -> Matrix:
    m = raw.FS_MATRIX()
    if not raw.FPDFPageObj_GetMatrix(obj, m):
        return Matrix()
    return Matrix(m.a, m.b, m.c, m.d, m.e, m.f)


def _color(getter, obj) -> tuple[str, float] | None:
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    if not getter(obj, r, g, b, a):
        return None
    return hex_color(r.value, g.value, b.value), a.value / 255


@dataclass
class Clip:
    """자르기 영역(픽셀). box 는 감싸는 네모, shapes 는 네모가 아닌 자르기 모양들."""

    box: tuple[float, float, float, float]
    shapes: list[list[tuple[float, float]]] = field(default_factory=list)


@dataclass
class Item:
    obj: object
    kind: int
    parents: tuple
    parent: Matrix  # 감싼 묶음들의 변환(쪽 → 픽셀까지)
    alpha: float
    clip: Clip
    box: tuple[float, float, float, float]  # 픽셀(왼, 위, 오른, 아래)


def _segments(count: int, get, raw, m: Matrix) -> PathBuilder:
    pb = PathBuilder()
    pending: list[tuple[float, float]] = []
    x, y = ctypes.c_float(), ctypes.c_float()
    for i in range(count):
        seg = get(i)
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
    return pb


def _cross(a, b):
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def _empty(b) -> bool:
    return b[2] <= b[0] or b[3] <= b[1]


class Reader:
    """쪽 하나를 순서대로 읽어 Collector 에 넣는다."""

    def __init__(self, raw, pdf, page, col: Collector, to_px: Matrix, isolated: Isolated, dense: int):
        self.raw, self.pdf, self.col, self.to_px, self.isolated, self.dense = raw, pdf, col, to_px, isolated, dense
        self.small = col.long * SMALL
        self.page = page
        textpage = page.get_textpage()
        try:
            self.chars = read_chars(raw, textpage.raw)
        finally:
            textpage.close()
        self._words: set[str] | None = None
        self.traced = 0  # 모양으로 가져온 모르는 글자
        self.points = 0  # 그림 한 장으로 만든 작은 모양

    # 1) 요소를 그린 순서대로 한 줄로
    def items(self) -> list[Item]:
        raw, out = self.raw, []
        canvas = Clip((0, 0, self.col.out.width, self.col.out.height))

        def walk(obj, parents: tuple, parent: Matrix, alpha: float, clip: Clip) -> None:
            kind = raw.FPDFPageObj_GetType(obj)
            clip = self._clip(obj, parent, clip)
            if _empty(clip.box):
                return
            if kind == raw.FPDF_PAGEOBJ_FORM:
                if len(parents) > 12:
                    return
                color = _color(raw.FPDFPageObj_GetFillColor, obj)  # 묶음 전체에 걸린 투명도
                inner = _matrix(raw, obj).then(parent)
                for i in range(raw.FPDFFormObj_CountObjects(obj)):
                    walk(raw.FPDFFormObj_GetObject(obj, i), (*parents, obj), inner, alpha * (color[1] if color else 1), clip)
                return
            l, b, r, t = (ctypes.c_float() for _ in range(4))
            if not raw.FPDFPageObj_GetBounds(obj, l, b, r, t):
                self.col.out.skipped += 1
                return
            corners = [parent.apply(x, y) for x in (l.value, r.value) for y in (b.value, t.value)]
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            box = (min(xs), min(ys), max(xs), max(ys))
            if box[2] < clip.box[0] or box[3] < clip.box[1] or box[0] > clip.box[2] or box[1] > clip.box[3]:
                return  # 자르기 영역 밖: 원본에서도 안 보인다
            out.append(Item(obj, kind, parents, parent, alpha, clip, box))

        for i in range(raw.FPDFPage_CountObjects(self.page.raw)):
            walk(raw.FPDFPage_GetObject(self.page.raw, i), (), self.to_px, 1.0, canvas)
        return out

    def _clip(self, obj, parent: Matrix, outer: Clip) -> Clip:
        raw = self.raw
        path = raw.FPDFPageObj_GetClipPath(obj)
        count = raw.FPDFClipPath_CountPaths(path) if path else 0
        if count <= 0:
            return outer
        box, shapes = outer.box, list(outer.shapes)
        for n in range(count):
            k = raw.FPDFClipPath_CountPathSegments(path, n)
            if k <= 0:
                continue
            pb = _segments(k, lambda i, n=n: raw.FPDFClipPath_GetPathSegment(path, n, i), raw, parent)
            x, y, w, h = pb.box()
            pts = [p for _, ps in pb.segs for p in ps]
            box = _cross(box, (x, y, x + w, y + h))
            edge = 0.5
            rect = all(c != "C" for c, _ in pb.segs) and all(min(abs(px - x), abs(px - x - w)) < edge and min(abs(py - y), abs(py - y - h)) < edge for px, py in pts)
            if not rect:
                shapes.append(pts)
        return Clip(box, shapes)

    # 2) 순서대로 넣기
    def run(self) -> None:
        items = self.items()
        raw, col = self.raw, self.col
        i = 0
        while i < len(items):
            item = items[i]
            if item.kind == raw.FPDF_PAGEOBJ_PATH and self._small(item):
                j = i
                while j < len(items) and items[j].kind == raw.FPDF_PAGEOBJ_PATH and self._small(items[j]):
                    j += 1
                self._small_run(items[i:j])
                i = j
                continue
            if item.kind == raw.FPDF_PAGEOBJ_PATH:
                self.path(item)
            elif item.kind == raw.FPDF_PAGEOBJ_TEXT:
                self.text(item)
            elif item.kind in (raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_SHADING):
                j = i
                while j < len(items) and items[j].kind == item.kind:
                    j += 1
                run = items[i:j]
                # 잘게 나눠 넣은 사진(한 줄씩 · 한 칸씩)은 붙어 있는 것끼리 한 장으로
                groups = clusters([r.box for r in run], col.long * 0.002) if len(run) > 12 else [[n] for n in range(len(run))]
                for g in groups:
                    self.picture([run[n] for n in g], "photo" if item.kind == raw.FPDF_PAGEOBJ_IMAGE else "shade")
                i = j
                continue
            else:
                col.out.skipped += 1
            i += 1

    def _small(self, item: Item) -> bool:
        return max(item.box[2] - item.box[0], item.box[3] - item.box[1]) <= self.small

    def _small_run(self, run: list[Item]) -> None:
        col = self.col
        if len(run) > self.dense:
            col.cut()
            mark = col.mark()
            for item in run:
                self.path(item)
                if len(col.out.layers) - mark[0] > self.dense or col.out.truncated > mark[4]:
                    col.rollback(mark)
                    for g in clusters([r.box for r in run], col.long * 0.015):
                        self.picture([run[n] for n in g], "points")
                        self.points += len(g)
                    return
            return
        for item in run:
            self.path(item)

    def picture(self, items: list[Item], role: str) -> None:
        """요소 몇 개를 투명 바탕 그림 조각으로."""
        boxes = [b for b in (_cross(r.box, r.clip.box) for r in items) if b[2] >= b[0] and b[3] >= b[1]]
        if not boxes:
            return
        # 가장자리 한 줄이 반올림으로 잘리지 않게 2픽셀 넉넉히(자르기는 PDFium 이 한다)
        box = (max(0, floor(min(b[0] for b in boxes)) - 2), max(0, floor(min(b[1] for b in boxes)) - 2),
               min(self.col.out.width, ceil(max(b[2] for b in boxes)) + 2), min(self.col.out.height, ceil(max(b[3] for b in boxes)) + 2))
        if _empty(box):
            return
        image = self.isolated.render([(r.obj, r.parents) for r in items], box)
        ink = image.getchannel("A").getbbox()
        if ink is None:
            return
        self.col.image(image.crop(ink), (box[0] + ink[0], box[1] + ink[1], ink[2] - ink[0], ink[3] - ink[1]), role)

    def path(self, item: Item) -> None:
        raw, obj, col = self.raw, item.obj, self.col
        m = _matrix(raw, obj).then(item.parent)
        fill_mode, stroke_on = ctypes.c_int(), ctypes.c_int()
        raw.FPDFPath_GetDrawMode(obj, fill_mode, stroke_on)
        fill = _color(raw.FPDFPageObj_GetFillColor, obj) if fill_mode.value else None
        stroke = _color(raw.FPDFPageObj_GetStrokeColor, obj) if stroke_on.value else None
        if fill is None and stroke is None:
            if fill_mode.value or stroke_on.value:  # 무늬 · 그러데이션 칠
                self.picture([item], "shade")
            return
        width = ctypes.c_float()
        raw.FPDFPageObj_GetStrokeWidth(obj, width)
        pb = _segments(raw.FPDFPath_CountSegments(obj), lambda i: raw.FPDFPath_GetPathSegment(obj, i), raw, m)
        if not pb.segs:
            return
        x, y, w, h = pb.box()
        c, slack = item.clip.box, 0.75
        over = (x < c[0] - slack, y < c[1] - slack, x + w > c[2] + slack, y + h > c[3] + slack)
        # 그림 가장자리(사용자가 고른 영역)에 걸친 것은 자르지 않는다: 편집기가 알아서 가리고, 끝까지 있어야 옮길 수 있다
        edge = (0, 0, col.out.width, col.out.height)
        cut = any(o and abs(a - b) > 0.01 for o, a, b in zip(over, c, edge, strict=True))
        if item.clip.shapes:
            pts = [p for _, ps in pb.segs for p in ps]
            if len(pts) > 400 or not all(inside(p, shape) for shape in item.clip.shapes for p in pts):
                return self.picture([item], "shape")
        # 굵기 0 선은 PDF 에서 "가장 얇은 선"(1 장치 픽셀)
        line = max(width.value * m.scale(), 1.0) if stroke else 0.0
        dash = raw.FPDFPageObj_GetDashCount(obj) > 0 if stroke else False
        evenodd = fill_mode.value == raw.FPDF_FILLMODE_ALTERNATE
        area = outline = pb
        if cut:  # 자르기 네모에 걸친 것은 잘라서(여전히 고칠 수 있는 모양)
            flat = flatten(orient(pb.segs, evenodd) if fill else pb.segs)
            area = PathBuilder([seg for sub in split(flat) for seg in clip_polygon(sub, c)] if fill else [])
            outline = PathBuilder(clip_lines(flat, c) if stroke else [])
            evenodd = False
        if fill and stroke and (cut or abs(fill[1] - stroke[1]) > 0.02):  # 칠과 테두리를 따로: 잘린 변에는 테두리가 없고, 투명도가 다를 수도 있다
            col.path(area, None, 0, fill[0], fill[1] * item.alpha, False, evenodd)
            col.path(outline, stroke[0], line, None, stroke[1] * item.alpha, dash)
            return
        col.path(area if fill else outline, stroke[0] if stroke else None, line, fill[0] if fill else None, (fill or stroke)[1] * item.alpha, dash, evenodd)

    def text(self, item: Item) -> None:
        raw, obj, col = self.raw, item.obj, self.col
        if raw.FPDFTextObj_GetTextRenderMode(obj) in (raw.FPDF_TEXTRENDERMODE_INVISIBLE, raw.FPDF_TEXTRENDERMODE_CLIP):
            return
        chars = self.chars.get(ctypes.cast(obj, ctypes.c_void_p).value or 0, [])
        m = _matrix(raw, obj).then(item.parent)
        fs = ctypes.c_float()
        raw.FPDFTextObj_GetFontSize(obj, fs)
        up = hypot(m.c, m.d)
        size = fs.value * up
        if size <= 0 or not chars:
            return
        rotation = degrees(atan2(m.b, m.a))
        rotation = 0.0 if abs(rotation) < 0.5 else rotation
        color, alpha = _color(raw.FPDFPageObj_GetFillColor, obj) or ("#000000", 1.0)
        font, bold, italic = font_of(raw, obj)
        along = hypot(m.a, m.b) or 1
        scale = self.to_px.scale()
        direction = (m.a / along, -m.b / along)  # 쪽 좌표는 위가 +y
        if any(c.unknown for c in chars):
            if self._words is None:
                self._words = words_of(self.pdf)
            solve_ligatures(chars, self._words)
        parts = pieces(chars, size / scale, direction)
        group = col.new_group() if any(p.unknown for p in parts) and len(parts) > 1 else None
        for part in parts:
            first = part.chars[0]
            if part.unknown:
                self._glyph(item, first, color, alpha * item.alpha, group)
                continue
            text, slanted = plain(part.text.rstrip() + (" " if part.text.endswith(" ") else ""))
            x, y = self.to_px.apply(first.x, first.y)
            last = next(c for c in reversed(part.chars) if not c.text.isspace())
            end = abs((last.x - first.x) * direction[0] + (last.y - first.y) * direction[1]) * scale
            end += (last.box[2] - last.x) * scale if rotation == 0 and last.box[2] > last.x else size * 0.5
            count = len(col.out.layers)
            col.text(text, x + m.c / up * ASCENT * size, y + m.d / up * ASCENT * size, size, color, rotation, alpha * item.alpha, font, bold, italic or slanted, end)
            if group and len(col.out.layers) > count:
                col.out.layers[-1]["group"] = group
                col.cut()

    def _glyph(self, item: Item, char, color: str, alpha: float, group: str | None) -> None:
        """모르는 글자 하나를 모양으로."""
        x0, y1 = self.to_px.apply(char.box[0], char.box[1])
        x1, y0 = self.to_px.apply(char.box[2], char.box[3])
        if x1 - x0 < 0.5 or y1 - y0 < 0.5:
            return
        segs = self.isolated.trace(item.obj, item.parents, (floor(x0 - 1), floor(y0 - 1), ceil(x1 + 1), ceil(y1 + 1)))
        if not segs:
            return
        self.col.cut()
        count = len(self.col.out.layers)
        self.col.path(PathBuilder(segs), None, 0, color, alpha, False, True)
        self.col.cut()
        if len(self.col.out.layers) > count:
            self.traced += 1
            if group:
                self.col.out.layers[-1]["group"] = group


@one_at_a_time
def extract(path: Path, index: int, region: tuple[float, float, float, float] | None = None) -> Collected:
    """index 쪽(0부터)의 모양. region 은 쪽 왼쪽 위 기준 비율 (x, y, w, h), 없으면 쪽 전체."""
    _, raw = _lib()
    pdf = _open(path)
    try:
        if not 0 <= index < len(pdf):
            raise PdfInvalid("page out of range")
        for dense in DENSE:
            page = pdf[index]
            page.set_rotation(0)
            left, bottom, right, top = _box(page)
            pw, ph = right - left, top - bottom
            rx, ry, rw, rh = region or (0, 0, 1, 1)
            rx, ry = rx * pw, ry * ph
            rw, rh = max(rw * pw, 1), max(rh * ph, 1)
            long = max(rw, rh)
            s = min(max(300 / 72, TARGET_LONG / long), MAX_LONG / long)
            to_px = Matrix(s, 0, 0, -s, -(left + rx) * s, (top - ry) * s)
            col = Collector(rw * s, rh * s, max(72, min(1200, round(72 * s))))
            reader = Reader(raw, pdf, page, col, to_px, Isolated(raw, page, s, rx * s, ry * s), dense)
            reader.run()
            page.close()
            if not col.out.truncated and len(col.out.layers) < MAX_LAYERS:
                break
        out = col.finish()
        out.traced, out.points = reader.traced, reader.points
        return out
    finally:
        pdf.close()
