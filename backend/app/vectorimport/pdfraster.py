"""PDF 요소 몇 개만 골라 투명 바탕에 그리기(사진 · 그러데이션 · 점이 너무 많은 그림), 글자 모양 따기.

PDFium 이 그린 그대로라서 자르기 · 투명도 · 부드러운 가장자리가 원본과 같다.
"""

import ctypes

import numpy as np
from PIL import Image

from .winding import Segment

Box = tuple[float, float, float, float]  # (왼, 위, 오른, 아래) 픽셀
TRACE_SCALE = 8  # 글자 모양을 딸 때 키우는 배율


class Isolated:
    """쪽의 모든 요소를 끄고, 부탁받은 것만 켜서 그린다."""

    def __init__(self, raw, page, scale: float, left_px: float, top_px: float):
        """left_px · top_px: 쪽 왼쪽 위에서 가져올 영역까지의 거리(픽셀)."""
        self.raw, self.page, self.scale = raw, page, scale
        self.left, self.top = left_px, top_px
        self.off = False

    def _all_off(self) -> None:
        if self.off:
            return
        for i in range(self.raw.FPDFPage_CountObjects(self.page.raw)):
            self._set(self.raw.FPDFPage_GetObject(self.page.raw, i), False)
        self.off = True

    def _set(self, obj, on: bool) -> None:
        self.raw.FPDFPageObj_SetIsActive(obj, on)
        if self.raw.FPDFPageObj_GetType(obj) == self.raw.FPDF_PAGEOBJ_FORM:
            for i in range(self.raw.FPDFFormObj_CountObjects(obj)):
                self._set(self.raw.FPDFFormObj_GetObject(obj, i), on)

    def render(self, objects: list[tuple], box: Box, zoom: int = 1) -> Image.Image:
        """objects: [(요소, 감싼 묶음들)]. box 안쪽을 투명 바탕 RGBA 로."""
        raw = self.raw
        self._all_off()
        chosen = {}
        for obj, parents in objects:
            for o in (*parents, obj):
                chosen[ctypes.cast(o, ctypes.c_void_p).value] = o
        for o in chosen.values():
            raw.FPDFPageObj_SetIsActive(o, True)
        w, h = max(1, round((box[2] - box[0]) * zoom)), max(1, round((box[3] - box[1]) * zoom))
        s = self.scale * zoom
        data = np.zeros((h, w, 4), np.uint8)
        bitmap = raw.FPDFBitmap_CreateEx(w, h, raw.FPDFBitmap_BGRA, data.ctypes.data_as(ctypes.c_void_p), w * 4)
        try:
            pw, ph = self.page.get_size()
            raw.FPDF_RenderPageBitmap(bitmap, self.page.raw, round(-(self.left + box[0]) * zoom), round(-(self.top + box[1]) * zoom),
                                      max(1, round(pw * s)), max(1, round(ph * s)), 0, raw.FPDF_REVERSE_BYTE_ORDER)
        finally:
            raw.FPDFBitmap_Destroy(bitmap)
            for o in chosen.values():
                raw.FPDFPageObj_SetIsActive(o, False)
        return Image.fromarray(data, "RGBA")

    def trace(self, obj, parents: tuple, box: Box) -> list[Segment]:
        """요소가 칠한 곳의 테두리(픽셀 좌표 패스). 어떤 글자인지 모르는 기호를 모양 그대로 옮길 때."""
        from contourpy import FillType, contour_generator

        image = np.asarray(self.render([(obj, parents)], box, TRACE_SCALE))[..., 3].astype(float)
        padded = np.pad(image, 1)
        polygons, offsets = contour_generator(z=padded, fill_type=FillType.OuterOffset).filled(127.5, np.inf)
        segs: list[Segment] = []
        for points, offset in zip(polygons, offsets, strict=True):
            for a, b in zip(offset[:-1], offset[1:], strict=True):
                ring = _thin(points[a:b - 1], 0.35)
                if len(ring) < 3:
                    continue
                pts = [(box[0] + (x - 0.5) / TRACE_SCALE, box[1] + (y - 0.5) / TRACE_SCALE) for x, y in ring]
                segs += [("M", [pts[0]]), *(("L", [p]) for p in pts[1:]), ("Z", [])]
        return segs


def _thin(ring: np.ndarray, tolerance: float) -> np.ndarray:
    """거의 곧은 곳의 점을 뺀다(Douglas–Peucker, 닫힌 고리는 가장 먼 점에서 둘로)."""
    if len(ring) < 8:
        return ring

    def line(pts: np.ndarray) -> list[int]:
        keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
        while stack:
            i, j = stack.pop()
            if j - i < 2:
                continue
            d = pts[j] - pts[i]
            n = np.hypot(*d) or 1.0
            off = np.abs((pts[i + 1:j, 0] - pts[i, 0]) * d[1] - (pts[i + 1:j, 1] - pts[i, 1]) * d[0]) / n
            k = int(off.argmax())
            if off[k] > tolerance:
                keep.add(i + 1 + k)
                stack += [(i, i + 1 + k), (i + 1 + k, j)]
        return sorted(keep)

    far = int(np.hypot(*(ring - ring[0]).T).argmax())
    first, second = ring[:far + 1], np.vstack([ring[far:], ring[:1]])
    return np.vstack([first[line(first)], second[line(second)][1:-1]])


def clusters(boxes: list[Box], gap: float) -> list[list[int]]:
    """가까이 있는 상자끼리 묶은 번호 목록(떨어진 점 그림을 따로 옮길 수 있게)."""
    cells: dict[tuple[int, int], int] = {}
    parent = list(range(len(boxes)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    gap = max(gap, 1.0)
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        for cx in range(int(x0 // gap), int(x1 // gap) + 1):
            for cy in range(int(y0 // gap), int(y1 // gap) + 1):
                parent[root(cells.setdefault((cx, cy), i))] = root(i)
    for (cx, cy), i in list(cells.items()):
        for nx, ny in ((cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1), (cx - 1, cy + 1)):
            if (nx, ny) in cells:
                parent[root(i)] = root(cells[(nx, ny)])
    out: dict[int, list[int]] = {}
    for i in range(len(boxes)):
        out.setdefault(root(i), []).append(i)
    return sorted(out.values(), key=lambda g: g[0])
