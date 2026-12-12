"""한 장으로 붙은 모식도 떼기: 흰 바탕 위의 물체 · 화살표 · 글자 줄을 따로 꺼낸다.

AI 를 쓰지 않고 픽셀이 이어진 모양만 본다. 물체와 글자는 원래 픽셀 그대로 잘라 내고(바깥은 투명), 화살표만 고칠 수 있는 화살표로 바꾼다.
무슨 글자인지는 읽지 않는다: 자리 · 굵기 · 색만 알려 주고, 사용자가 치면 화면에서 글자로 바꾼다.
장면 = 물체 하나 + 그 물체로 들어오는 화살표 + 그 둘에 딸린 글자.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import ConvexHull

INK = 244          # 이보다 어두우면 그려진 것
FAINT = 254        # 물체 · 글자 가장자리의 옅은 픽셀까지 같이 가져온다
OBJECT = 0.06      # 짧은 변의 6% 보다 크면 물체
MOST_OBJECTS, MOST_LINES = 24, 120
NEAR8 = np.ones((3, 3), bool)
Box = tuple[int, int, int, int]  # x0, y0, x1, y1


@dataclass
class Thing:
    box: Box
    area: np.ndarray           # box 안에서 이 조각의 자리
    kind: str                  # object · text
    scene: int | None = None
    bold: bool = False
    tall: float = 0            # 글자: 큰 글자의 높이(픽셀)
    color: str = "#000000"
    caption: bool = False      # 물체의 이름(화살표에 딸린 설명이 아닌 것)


@dataclass
class Arrow:
    tail: tuple[float, float]
    tip: tuple[float, float]
    width: float
    head: float                # 0 이면 화살촉이 없는 선
    both: bool
    color: str
    scene: int | None = None
    start: int | None = None
    box: Box = field(default=(0, 0, 0, 0))


def _box(at) -> Box:
    return at[1].start, at[0].start, at[1].stop, at[0].stop


def _join(a: Box, b: Box) -> Box:
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _gap(a: Box, b: Box) -> float:
    """두 네모 사이 거리(겹치면 0)."""
    return float(np.hypot(max(a[0] - b[2], b[0] - a[2], 0), max(a[1] - b[3], b[1] - a[3], 0)))


def _off(a: Box, b: Box) -> float:
    """a 가 b 의 위 · 아래 · 옆 어디에 있는지에 맞춰, 가운데가 얼마나 어긋났는지."""
    dx, dy = abs(a[0] + a[2] - b[0] - b[2]) / 2, abs(a[1] + a[3] - b[1] - b[3]) / 2
    aside = max(a[0] - b[2], b[0] - a[2]) > max(a[1] - b[3], b[1] - a[3])
    return dy if aside else dx


def _hull(mask: np.ndarray) -> np.ndarray:
    """조각을 감싸는 볼록한 자리(점으로 찍은 껍질의 낱낱의 점까지 한 물체로)."""
    rows = np.flatnonzero(mask.any(axis=1))
    left = mask[rows].argmax(axis=1)
    right = mask.shape[1] - 1 - mask[rows][:, ::-1].argmax(axis=1)
    points = np.column_stack([np.concatenate([left, right]), np.concatenate([rows, rows])])
    ring = points[ConvexHull(points).vertices]
    sheet = Image.new("1", (mask.shape[1], mask.shape[0]))
    ImageDraw.Draw(sheet).polygon([(int(x), int(y)) for x, y in ring], fill=1, outline=1)
    return np.asarray(sheet, bool) | mask


def _hex(pixels: np.ndarray) -> str:
    """가장 어두운 쪽 픽셀들의 가운데 색(가장자리의 섞인 색은 뺀다)."""
    light = pixels.sum(axis=1)
    core = pixels[light <= np.percentile(light, 40)]
    return "#" + "".join(f"{int(v):02x}" for v in np.median(core, axis=0))


def _arrow(mask: np.ndarray, at: Box, longest: int) -> Arrow | None:
    """곧은 선 하나(한쪽이나 양쪽 끝이 넓으면 화살촉). 아니면 None."""
    ys, xs = np.nonzero(mask)
    points = np.column_stack([xs, ys]).astype(float) + 0.5
    middle = points.mean(axis=0)
    axis = np.linalg.eigh(np.cov((points - middle).T) + np.eye(2) * 1e-9)[1][:, 1]
    along, across = (points - middle) @ axis, (points - middle) @ np.array([-axis[1], axis[0]])
    length, breadth = np.ptp(along) + 1, np.ptp(across) + 1
    if length < longest * 0.035 or breadth > length * 0.35:
        return None
    bins = max(8, min(60, int(length / 2)))
    place = np.minimum(((along - along.min()) / length * bins).astype(int), bins - 1)
    wide = np.zeros(bins)
    for k in range(bins):
        here = across[place == k]
        wide[k] = np.ptp(here) + 1 if len(here) else 0
    shaft = float(np.median(wide))
    if (wide == 0).any() or shaft > length * 0.12 or len(points) < 0.7 * wide.sum() * length / bins:  # 점선 · 둥근 선은 빼고
        return None
    edge = max(2, round(bins * 0.35))
    first, last = wide[:edge].max() > shaft * 1.7, wide[-edge:].max() > shaft * 1.7
    if wide[edge:-edge].max(initial=0) > shaft * 1.6:  # 가운데가 불룩하면 선이 아니다
        return None
    ends = [middle + axis * along.min() + (at[0], at[1]), middle + axis * along.max() + (at[0], at[1])]
    head = 0.0
    if first or last:
        side = (wide[::-1] if last else wide)[:edge]  # 화살촉 쪽 끝에서부터: 자루보다 넓은 데까지가 화살촉
        head = float((np.flatnonzero(side > shaft * 1.3)[-1] + 1) * length / bins)
    if first and not last:
        ends.reverse()
    center = np.median(across)  # 화살촉이 치우쳐 있어도 자루의 가운데를 지나게
    shift = np.array([-axis[1], axis[0]]) * center
    tail, tip = ends[0] + shift, ends[1] + shift
    return Arrow((float(tail[0]), float(tail[1])), (float(tip[0]), float(tip[1])), max(1.0, shaft - 1), head, bool(first and last), "#000000", box=at)


def _lines(boxes: list[Box], unit: float) -> list[list[int]]:
    """글자 조각들을 가로줄로 묶는다(띄어쓰기까지 한 줄)."""
    groups = [([i], b) for i, b in enumerate(boxes)]
    merged = True
    while merged:
        merged = False
        groups.sort(key=lambda g: (g[1][0], g[1][1]))
        out: list[tuple[list[int], Box]] = []
        for ids, b in groups:
            for k, (theirs, o) in enumerate(out):
                shared = min(b[3], o[3]) - max(b[1], o[1])
                if shared >= 0.5 * min(b[3] - b[1], o[3] - o[1]) and max(b[0] - o[2], o[0] - b[2]) <= unit * 0.95 and max(b[3], o[3]) - min(b[1], o[1]) < unit * 2.6:
                    out[k] = (theirs + ids, _join(o, b))
                    merged = True
                    break
            else:
                out.append((ids, b))
        groups = out
    return [g[0] for g in groups]


def find(rgb: np.ndarray) -> tuple[list[Thing], list[Arrow], int]:
    """(물체 · 글자 줄, 화살표, 장면 수). 흰 바탕의 모식도가 아니면 빈 목록."""
    height, width = rgb.shape[:2]
    dark = rgb.min(axis=2)
    ink = dark < INK
    edge = np.concatenate([ink[0], ink[-1], ink[:, 0], ink[:, -1]])
    if min(height, width) < 40 or edge.mean() > 0.1 or ink.mean() > 0.6:
        return [], [], 0
    short, longest = min(height, width), max(height, width)
    reach = max(1, round(short / 900))

    raw, count = ndimage.label(ink, NEAR8)
    spots = ndimage.find_objects(raw)
    arrows: list[Arrow] = []
    taken = np.zeros(ink.shape, bool)
    for k, at in enumerate(spots, start=1):
        box = _box(at)
        if max(box[2] - box[0], box[3] - box[1]) < longest * 0.025:
            continue
        mine = raw[at] == k
        arrow = _arrow(mine, box, longest)
        if arrow:
            arrow.color = _hex(rgb[at][mine])
            arrows.append(arrow)
            taken[at] |= mine

    # 물체: 조금 부풀려 이은 덩어리 가운데 큰 것. 속(껍질 안 · 구멍)까지 물체로 본다
    grown, _ = ndimage.label(ndimage.binary_dilation(ink & ~taken, NEAR8, iterations=reach), NEAR8)
    owner = np.zeros(ink.shape, np.int32)
    objects: list[Thing] = []
    found = [(k, _box(at), at) for k, at in enumerate(ndimage.find_objects(grown), start=1)]
    for k, box, at in sorted(found, key=lambda f: -(f[1][2] - f[1][0]) * (f[1][3] - f[1][1])):
        if min(box[2] - box[0], box[3] - box[1]) < short * OBJECT:
            continue
        pad = 2
        box = max(0, box[0] - pad), max(0, box[1] - pad), min(width, box[2] + pad), min(height, box[3] + pad)
        at = np.s_[box[1]:box[3], box[0]:box[2]]
        mine = ndimage.binary_dilation(_hull(grown[at] == k), NEAR8, iterations=pad)
        if (owner[at][mine] > 0).mean() > 0.5:
            continue
        mine &= (owner[at] == 0) & ~taken[at]
        objects.append(Thing(box, mine, "object"))
        owner[at][mine] = len(objects)
    if not objects or len(objects) > MOST_OBJECTS:
        return [], [], 0

    # 글자: 물체도 화살표도 아닌 나머지. 물체에 붙은 부스러기는 물체로
    rest = [(k, _box(at), at) for k, at in enumerate(spots, start=1) if not taken[at][raw[at] == k].any() and not owner[at][raw[at] == k].any()]
    heights = [b[3] - b[1] for _, b, _ in rest if b[3] - b[1] >= max(5, short * 0.006)]
    things = list(objects)
    texts: list[Thing] = []
    if heights:
        unit = float(np.percentile(heights, 60))
        lines = _lines([b for _, b, _ in rest], unit)
        if len(lines) > MOST_LINES:
            return [], [], 0
        for ids in lines:
            box = rest[ids[0]][1]
            for i in ids[1:]:
                box = _join(box, rest[i][1])
            if box[3] - box[1] < unit * 0.4 and box[2] - box[0] < unit * 0.4:
                continue  # 먼지
            pad = 2
            box = max(0, box[0] - pad), max(0, box[1] - pad), min(width, box[2] + pad), min(height, box[3] + pad)
            at = np.s_[box[1]:box[3], box[0]:box[2]]
            mine = np.isin(raw[at], [rest[i][0] for i in ids])
            solid = mine & (dark[at] < 128)
            line = Thing(box, ndimage.binary_dilation(mine, NEAR8, iterations=pad) & (owner[at] == 0) & ~taken[at], "text", color=_hex(rgb[at][mine]))
            each = [rest[i][1][3] - rest[i][1][1] for i in ids]
            line.tall = float(np.percentile(each, 85, method="higher"))
            if solid.any():
                tall = np.percentile(each, 80)
                line.bold = bool(4 * ndimage.distance_transform_edt(np.pad(solid, 1)).sum() / solid.sum() / tall > BOLD)
            texts.append(line)
        things += texts
        _assign(objects, arrows, texts, unit)
    else:
        _assign(objects, arrows, [], short * 0.03)
    return things, arrows, len(objects)


BOLD = 0.224  # 글자 획 굵기 ÷ 큰 글자 높이(보통 0.17~0.22, 굵은 글자 0.23~0.32)


def _assign(objects: list[Thing], arrows: list[Arrow], texts: list[Thing], unit: float) -> None:
    """장면 번호 매기기: 화살표를 따라간 순서(화살표가 없으면 위에서 아래 · 왼쪽부터)."""
    def nearest(point: tuple[float, float], skip: int | None = None) -> int | None:
        spot = (round(point[0]), round(point[1]), round(point[0]), round(point[1]))
        score = [(_gap(spot, o.box) + _off(spot, o.box) * 0.5, i) for i, o in enumerate(objects) if i != skip]
        return min(score)[1] if score else None

    for a in arrows:
        if a.head:
            a.scene = nearest(a.tip)
            a.start = nearest(a.tail, skip=a.scene)

    # 위아래로 붙은 줄은 한 덩어리로 보고 같은 주인을 정한다
    blocks: list[tuple[list[Thing], Box]] = []
    for t in sorted(texts, key=lambda t: t.box[1]):
        for k, (members, b) in enumerate(blocks):
            shared = min(b[2], t.box[2]) - max(b[0], t.box[0])
            if 0 <= t.box[1] - b[3] + unit * 0.4 <= unit * 1.1 and shared > 0.3 * min(b[2] - b[0], t.box[2] - t.box[0]) and members[-1].bold == t.bold:
                blocks[k] = (members + [t], _join(b, t.box))
                break
        else:
            blocks.append(([t], t.box))
    for members, b in blocks:
        best: tuple[float, int | None, bool] = (float("inf"), None, False)
        for i, o in enumerate(objects):
            best = min(best, (_gap(b, o.box) + _off(b, o.box), i, True), key=lambda s: s[0])
        for a in arrows:
            flat = abs(a.tip[0] - a.tail[0]) >= abs(a.tip[1] - a.tail[1])
            beside = max(b[1] - a.box[3], a.box[1] - b[3]) > 0 if flat else max(b[0] - a.box[2], a.box[0] - b[2]) > 0
            if beside and a.scene is not None:  # 화살표 설명은 자루 옆에 있다(끝에 있으면 물체 이름)
                best = min(best, (_gap(b, a.box) + _off(b, a.box), a.scene, False), key=lambda s: s[0])
        for t in members:
            t.scene, t.caption = best[1], best[2]

    follows = {a.start: a.scene for a in arrows if a.head and not a.both and a.start is not None}
    reading = sorted(range(len(objects)), key=lambda i: (round(sum(objects[i].box[1::2]) / 2 / max(1, max(o.box[3] - o.box[1] for o in objects) * 0.6)), objects[i].box[0]))
    order: list[int] = []
    for first in [i for i in reading if i not in follows.values()] + reading:
        here: int | None = first
        while here is not None and here not in order:
            order.append(here)
            here = follows.get(here)
    rank = {old: new for new, old in enumerate(order)}
    for i, o in enumerate(objects):
        o.scene = rank[i]
    for item in [*texts, *arrows]:
        if item.scene is not None:
            item.scene = rank[item.scene]
    for a in arrows:
        if a.start is not None:
            a.start = rank[a.start]


def take_apart(png: bytes) -> dict | None:
    """PNG → {pieces: [(PNG, Thing)], arrows, scenes}. 나눌 것이 없으면 None."""
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    paper = Image.new("RGB", image.size, "#ffffff")
    paper.paste(image, mask=image.getchannel("A"))
    rgb = np.asarray(paper)
    things, arrows, scenes = find(rgb)
    if len(things) < 2:
        return None
    pieces = []
    for t in things:
        x0, y0, x1, y1 = t.box
        cut = np.dstack([rgb[y0:y1, x0:x1], np.where(t.area, 255, 0).astype(np.uint8)])
        buf = io.BytesIO()
        Image.fromarray(cut, "RGBA").save(buf, "PNG")
        pieces.append((buf.getvalue(), t))
    return {"pieces": pieces, "arrows": arrows, "scenes": scenes}
