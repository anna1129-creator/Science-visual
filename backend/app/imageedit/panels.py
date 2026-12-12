"""사진 한 장에 든 여러 칸(a, b, c …) 나누기: 칸 사이의 흰 틈을 찾아 자른다. 픽셀은 다시 계산하지 않고 그대로 잘라 낸다."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image
from scipy import ndimage

WHITE = 244        # 이보다 밝으면 빈 종이로 본다(압축 때문에 완전한 흰색이 아닌 것까지)
SMALL = 0.02       # 전체의 2% 보다 작은 조각(칸 글자 · 축 이름)은 가장 가까운 칸에 붙인다
MOST = 16
Box = tuple[int, int, int, int]  # x0, y0, x1, y1


def _gap(a: Box, b: Box) -> int:
    return max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3], 0)


def _join(a: Box, b: Box) -> Box:
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def find(rgb: np.ndarray) -> list[Box]:
    """칸마다의 네모(왼쪽 위부터). 나눌 수 없으면 빈 목록."""
    height, width = rgb.shape[:2]
    ink = rgb.min(axis=2) < WHITE
    step = max(1, round(max(height, width) / 700))  # 큰 사진은 줄여서 찾는다(잉크가 하나라도 있으면 잉크)
    rows, cols = -(-height // step), -(-width // step)
    padded = np.zeros((rows * step, cols * step), bool)
    padded[:height, :width] = ink
    small = padded.reshape(rows, step, cols, step).any(axis=(1, 3))
    for share in (0.006, 0.01, 0.016, 0.024):
        reach = max(1, round(max(rows, cols) * share / 2))
        marks, count = ndimage.label(ndimage.binary_dilation(small, np.ones((3, 3), bool), iterations=reach), np.ones((3, 3), int))
        if count < 2:
            return []
        boxes: list[Box] = []
        for at in ndimage.find_objects(np.where(small, marks, 0)):
            if at is not None:
                boxes.append((at[1].start, at[0].start, at[1].stop, at[0].stop))
        big = [b for b in boxes if (b[2] - b[0]) * (b[3] - b[1]) >= rows * cols * SMALL]
        if len(big) < 2:
            return []
        for piece in boxes:
            if piece not in big:
                near = min(range(len(big)), key=lambda k: _gap(big[k], piece))
                big[near] = _join(big[near], piece)
        merged = True
        while merged:  # 겹친 칸은 하나로(잘린 조각이 서로 겹치면 같은 픽셀이 두 번 나온다)
            merged = False
            for i in range(len(big)):
                for j in range(i + 1, len(big)):
                    if big[i][0] < big[j][2] and big[j][0] < big[i][2] and big[i][1] < big[j][3] and big[j][1] < big[i][3]:
                        big[i] = _join(big[i], big.pop(j))
                        merged = True
                        break
                if merged:
                    break
        if len(big) < 2:
            return []
        if len(big) <= MOST:
            full = [(b[0] * step, b[1] * step, min(width, b[2] * step), min(height, b[3] * step)) for b in big]
            return sorted(full, key=lambda b: (b[1], b[0]))
    return []


def split(png: bytes) -> list[tuple[bytes, Box]]:
    """PNG 하나 → 칸마다의 (PNG, 네모)."""
    image = Image.open(io.BytesIO(png))
    paper = Image.new("RGB", image.size, "#ffffff")
    clear = image.convert("RGBA")
    paper.paste(clear, mask=clear.getchannel("A"))  # 투명한 곳은 빈 종이
    out = []
    for box in find(np.asarray(paper)):
        buf = io.BytesIO()
        image.crop(box).save(buf, "PNG")
        out.append((buf.getvalue(), box))
    return out
