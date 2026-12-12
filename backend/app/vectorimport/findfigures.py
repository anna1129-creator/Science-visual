"""논문 PDF 에서 그림이 있는 자리 찾기: 선 · 도형 · 사진이 모인 곳 + "Fig. N" 설명 글.

쪽을 고르고 네모를 그리는 일을 줄이려는 제안일 뿐이라, 사용자가 언제든 네모를 다시 그릴 수 있다.
"""

import ctypes
import re

from .pdfraster import clusters

Box = tuple[float, float, float, float]  # 쪽 왼쪽 위 기준 비율 (왼, 위, 오른, 아래)
CAPTION = re.compile(r"^\s*((?:Extended Data |Supplementary )?(?:Fig(?:ure)?s?\.?|Scheme|Chart|그림)\s*S?\d+[a-z]?)\s*(?:[|.:\-–]|$|(?-i:[A-Z가-힣(]))", re.I)
MAX_OBJECTS = 200_000


def _shapes(raw, page, size: Box) -> list[Box]:
    """글자가 아닌 요소들의 상자. 쪽 전체 바탕은 뺀다."""
    left, bottom, right, top = size
    pw, ph = right - left, top - bottom
    out: list[Box] = []
    l, b, r, t = (ctypes.c_float() for _ in range(4))
    for i in range(min(raw.FPDFPage_CountObjects(page.raw), MAX_OBJECTS)):
        obj = raw.FPDFPage_GetObject(page.raw, i)
        if raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_TEXT or not raw.FPDFPageObj_GetBounds(obj, l, b, r, t):
            continue
        box = (max(0.0, (l.value - left) / pw), max(0.0, (top - t.value) / ph), min(1.0, (r.value - left) / pw), min(1.0, (top - b.value) / ph))
        if box[2] < box[0] or box[3] < box[1] or (box[2] - box[0] > 0.85 and box[3] - box[1] > 0.8):
            continue
        if box[3] < 0.052:  # 쪽 머리말(잡지 이름 · 글 종류)
            continue
        w, h = box[2] - box[0], box[3] - box[1]
        if (h < 0.003 and w > 0.55) or (w < 0.003 and h > 0.55):  # 머리말 줄 · 단 나눔 줄: 그림끼리 이어 버린다
            continue
        out.append(box)
    return out


def _lines(raw, page, size: Box) -> list[tuple[Box, str]]:
    """이어진 글자 줄의 상자와 글자. 멀리 떨어진 글자(옆 그림의 이름)는 다른 줄로 나눈다."""
    left, bottom, right, top = size
    pw, ph = right - left, top - bottom
    textpage = page.get_textpage()
    out: list[tuple[Box, str]] = []
    l, r, b, t = (ctypes.c_double() for _ in range(4))
    box: list[float] | None = None
    last: tuple[float, float, float, float] | None = None
    text = ""

    def close() -> None:
        nonlocal box, text, last
        if box and text.strip():
            out.append((((box[0] - left) / pw, (top - box[3]) / ph, (box[2] - left) / pw, (top - box[1]) / ph), text.strip()))
        box, text, last = None, "", None

    try:
        for i in range(raw.FPDFText_CountChars(textpage.raw)):
            code = raw.FPDFText_GetUnicode(textpage.raw, i)
            if code in (10, 13):
                close()
                continue
            if code in (32, 160):
                text += " "
                continue
            raw.FPDFText_GetCharBox(textpage.raw, i, l, r, b, t)
            c = (l.value, b.value, r.value, t.value)
            if last is not None:
                em = raw.FPDFText_GetFontSize(textpage.raw, i) or 8
                em = max(4.0, min(40.0, em if em > 2 else 8))
                if max(c[0] - last[2], last[0] - c[2]) > em * 1.3 or max(c[1] - last[3], last[1] - c[3]) > em * 1.3:
                    close()
            box = [*c] if box is None else [min(box[0], c[0]), min(box[1], c[1]), max(box[2], c[2]), max(box[3], c[3])]
            text += chr(code) if code else ""
            last = c
        close()
        return out
    finally:
        textpage.close()


def _union(boxes: list[Box]) -> Box:
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _captions(lines: list[tuple[Box, str]]) -> list[tuple[Box, str]]:
    """줄의 맨 앞에서 시작하는 'Fig. N'. 본문 속 "Fig. 2 에서 보듯"은 같은 줄 왼쪽에 다른 글이 붙어 있다."""
    out = []
    for n, (box, text) in enumerate(lines):
        # 설명 글의 'Fig.' 과 '1' 이 떨어져 있기도 하다
        joined = " ".join(t for b, t in lines[n:n + 3] if abs(b[1] - box[1]) < 0.01)
        found = CAPTION.match(joined)
        if not found or not re.match(r"\s*(Ext|Sup|Fig|Scheme|Chart|그림)", text, re.I):
            continue
        before = any(b is not box and abs((b[1] + b[3]) / 2 - (box[1] + box[3]) / 2) < 0.006 and 0 <= box[0] - b[2] < 0.012 and t for b, t in lines)
        if not before:
            out.append((box, re.sub(r"\s+", " ", found.group(1)).strip()))
    return out


def page_figures(raw, page, size: Box) -> list[dict]:
    """한 쪽의 그림 자리들. [{label, caption(설명을 찾았는지), x, y, w, h}] 위에서 아래 순서."""
    shapes = _shapes(raw, page, size)
    if not shapes:
        return []
    lines = _lines(raw, page, size)
    groups = [[shapes[i] for i in g] for g in _near(shapes, 0.02)]
    # 가로줄만 있는 것은 표
    drawn = {_union(g) for g in groups if any(b[3] - b[1] > 0.004 for b in g)}
    blobs = [_union(g) for g in groups]
    # 얇은 줄(머리말 줄 · 단 나눔 줄)과 작은 표시(로고 · 기호)는 그림이 아니다
    blobs = [b for b in blobs if b[2] - b[0] > 0.03 and b[3] - b[1] > 0.02]
    captions = sorted(_captions(lines), key=lambda c: c[0][1])
    used: set[int] = set()
    found: list[tuple[Box, str, float | None]] = []  # (자리, 이름, 더 내려가면 안 되는 높이)
    for n, (cap, label) in enumerate(captions):
        above = max((c[0][3] for c in captions[:n] if c[0][3] <= cap[1]), default=0.0)
        # 보이지 않는 상자가 설명 글까지 내려온 그림도 있어, 대부분이 설명 위에 있으면 그 그림으로 본다
        mine = [i for i, b in enumerate(blobs) if i not in used and b[1] >= above - 0.01 and cap[1] - b[1] >= 0.75 * (b[3] - b[1])]
        if not mine:  # 설명이 그림 위나 옆에 있는 논문
            below = min((c[0][1] for c in captions[n + 1:] if c[0][1] > cap[3]), default=1.0)
            mine = [i for i, b in enumerate(blobs) if i not in used and b[1] >= cap[1] - 0.01 and b[3] <= below + 0.01]
            cut = 1.0
        else:
            cut = cap[1] - 0.003
        if not mine:
            continue
        used.update(mine)
        box = _union([blobs[i] for i in mine])
        box = (*box[:3], min(box[3], cut))
        if (box[2] - box[0]) * (box[3] - box[1]) >= 0.01:
            found.append((_with_labels(box, lines, cap), label, cut))
    for i, b in enumerate(blobs):
        banner = (b[0] < 0.01 and b[2] > 0.99) or (b[1] < 0.01 and b[3] > 0.99)  # 쪽 끝까지 닿는 띠
        if i not in used and b in drawn and not banner and (b[2] - b[0]) * (b[3] - b[1]) >= 0.08:
            found.append((_with_labels(b, lines, None), "", None))
    pad = 0.008
    out = []
    for (x0, y0, x1, y1), label, stop in sorted(found, key=lambda f: (round(f[0][1], 2), f[0][0])):
        x0, y0, x1, y1 = max(0.0, x0 - pad), max(0.0, y0 - pad), min(1.0, x1 + pad), min(1.0, y1 + pad, max(stop or 1.0, y1))
        out.append({"label": label, "caption": stop is not None, "x": round(x0, 4), "y": round(y0, 4), "w": round(x1 - x0, 4), "h": round(y1 - y0, 4)})
    return out


def _near(boxes: list[Box], gap: float) -> list[list[int]]:
    """가까운 것끼리(상자 좌표를 1000 배로 키워 격자로)."""
    return clusters([tuple(v * 1000 for v in b) for b in boxes], gap * 1000)


def _with_labels(box: Box, lines: list[tuple[Box, str]], caption: Box | None) -> Box:
    """그림에 붙은 짧은 글(축 이름 · 눈금 · 패널 글자)까지 넓힌다. 본문처럼 긴 줄과 설명 글은 넣지 않는다."""
    floor = caption[1] - 0.004 if caption and caption[1] >= box[3] - 0.015 else 1.0
    for _ in range(3):
        x0, y0, x1, y1 = box
        near = [b for b, t in lines if t and b[2] - b[0] < 0.22 and (b[3] - b[1] < 0.014 or b[3] - b[1] > b[2] - b[0]) and b[3] <= floor + 0.002
                and b[0] < x1 + 0.015 and b[2] > x0 - 0.015 and b[1] < y1 + 0.02 and b[3] > y0 - 0.02]
        grown = _union([box, *near])
        if grown == box:
            break
        box = grown
    return box[0], box[1], box[2], min(box[3], floor)
