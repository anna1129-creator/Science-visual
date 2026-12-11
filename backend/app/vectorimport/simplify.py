"""가져온 패스를 편집기의 선 · 화살표로 알아보기.

PDF · SVG 에는 화살표가 따로 없고 '선 하나 + 칠한 세모 하나'로 들어 있다. 그대로 두면 끝을 잡아 옮기거나
도형에 붙일(연결) 수 없으므로, 곧은 선은 line, 곧은 선 + 화살촉은 arrow 로 바꾼다. 굽은 선 + 화살촉은 한 묶음으로 둔다.
"""

import re
from math import hypot

Point = tuple[float, float]
_SEGMENT = re.compile(r"([MLCZ])([^MLCZ]*)")
FLAT = 0.75  # 곡선 조절점이 이만큼(픽셀) 안에 있으면 곧은 선


def _segments(d: str) -> list[tuple[str, list[Point]]]:
    out = []
    for cmd, body in _SEGMENT.findall(d):
        v = [float(n) for n in body.split()]
        out.append((cmd, list(zip(v[::2], v[1::2], strict=True))))
    return out


def _open_stroke(layer: dict) -> list[tuple[str, list[Point]]] | None:
    """굵기가 있는, 닫히지 않은 선 한 가닥이면 그 조각들."""
    if layer["kind"] != "path" or layer["width"] <= 0:
        return None
    segs = _segments(layer["d"])
    if len(segs) < 2 or segs[0][0] != "M" or any(c in "MZ" for c, _ in segs[1:]):
        return None
    return segs


def _along(p: Point, a: Point, u: Point) -> tuple[float, float]:
    """a 에서 u 방향으로 간 거리와 옆으로 벗어난 거리(부호 있음)."""
    dx, dy = p[0] - a[0], p[1] - a[1]
    return dx * u[0] + dy * u[1], dx * u[1] - dy * u[0]


def _direction(a: Point, b: Point) -> Point | None:
    length = hypot(b[0] - a[0], b[1] - a[1])
    return ((b[0] - a[0]) / length, (b[1] - a[1]) / length) if length > 1e-6 else None


def _straight(segs: list[tuple[str, list[Point]]]) -> tuple[Point, Point] | None:
    """점들이 모두 처음과 끝을 잇는 직선 위에 차례로 있으면 (시작, 끝)."""
    if len(segs) != 2:  # 꺾이는 점이 있는 선은 패스로 두어야 점을 고칠 수 있다
        return None
    a, b = segs[0][1][-1], segs[1][1][-1]
    u = _direction(a, b)
    if u is None:
        return None
    length = hypot(b[0] - a[0], b[1] - a[1])
    for p in segs[1][1]:
        t, off = _along(p, a, u)
        if abs(off) > FLAT or not -FLAT <= t <= length + FLAT:
            return None
    return a, b


def _ends(segs: list[tuple[str, list[Point]]]) -> list[tuple[Point, Point]]:
    """[(끝점, 바깥 방향)] 시작 쪽, 끝 쪽 차례."""
    pts = [p for _, ps in segs for p in ps]
    out = []
    for end, rest in ((pts[0], pts[1:]), (pts[-1], pts[-2::-1])):
        inner = next((p for p in rest if hypot(p[0] - end[0], p[1] - end[1]) > 0.5), None)
        u = _direction(inner, end) if inner else None
        out.append((end, u or (0.0, 0.0)))
    return out


def _head(layer: dict, stroke: dict, end: Point, u: Point) -> tuple[Point, float] | None:
    """layer 가 stroke 의 end 에 u 방향으로 달린 화살촉이면 (뾰족한 끝, 크기)."""
    if layer["kind"] != "path" or not layer["fill"] or u == (0.0, 0.0) or abs(layer["opacity"] - stroke["opacity"]) > 0.01:
        return None
    segs = _segments(layer["d"])
    if any(c == "C" for c, _ in segs) or sum(c == "M" for c, _ in segs) != 1:
        return None
    pts: list[Point] = []
    for _, ps in segs:
        pts += [p for p in ps if all(hypot(p[0] - q[0], p[1] - q[1]) > 0.05 for q in pts)]
    if not 3 <= len(pts) <= 4:
        return None
    at = sorted(((*_along(p, end, u), p) for p in pts), reverse=True)
    front, side, tip = at[0]
    length = front - at[-1][0]
    wide = max(s for _, s, _ in at) - min(s for _, s, _ in at)
    if length <= 0 or wide <= 0 or not 0.3 <= length / wide <= 4 or wide < stroke["width"]:
        return None
    sides = [s for _, s, _ in at[1:]]
    balanced = abs(max(sides) + min(sides)) <= wide * 0.2 and max(sides) > 0 > min(sides)
    if abs(side) > wide * 0.15 or not balanced:
        return None
    # 선 끝이 화살촉 안(또는 바로 앞뒤)에 있어야 이 선의 화살촉
    slack = max(stroke["width"], 2.0)
    if not at[-1][0] - slack <= 0 <= front + slack:
        return None
    edge = layer["width"]
    same_fill = layer["fill"] == stroke["color"]
    covered = edge >= wide * 0.25 and layer["color"] == stroke["color"]  # 굵은 테두리가 안쪽 색을 거의 가림
    if not (same_fill or covered) or (edge > 0 and layer["color"] != stroke["color"]):
        return None
    return (tip[0] + u[0] * edge / 2, tip[1] + u[1] * edge / 2), max(length, wide) + edge


def recognize(layers: list[dict]) -> list[dict]:
    """선 · 화살표를 알아본 새 레이어 목록(순서는 그대로)."""
    out: list[dict] = []
    i = 0
    while i < len(layers):
        layer = layers[i]
        segs = _open_stroke(layer)
        if segs is None:
            out.append(layer)
            i += 1
            continue
        ends = _ends(segs)
        heads: dict[int, tuple[Point, float]] = {}
        used = 0
        for nxt in layers[i + 1:i + 3]:  # 화살촉은 선 바로 다음에 그린다
            side = next((k for k in (1, 0) if k not in heads and _head(nxt, layer, *ends[k])), None)
            if side is None:
                break
            heads[side] = _head(nxt, layer, *ends[side])  # type: ignore[assignment]
            used += 1
        line = _straight(segs)
        if line is None:
            if used:
                for part in layers[i:i + 1 + used]:
                    part["group"] = f"g-{layer['id']}"
            out += layers[i:i + 1 + used]
            i += 1 + used
            continue
        a, b = line
        base = {k: layer[k] for k in ("id", "name", "visible", "locked", "opacity", "color", "width", "dash")}
        if heads:
            a, b = heads[0][0] if 0 in heads else a, heads[1][0] if 1 in heads else b
            if 1 not in heads:  # 화살표는 항상 (x2, y2) 쪽에 촉이 있다
                a, b = b, a
            base |= {"kind": "arrow", "head": round(min(1000.0, max(h for _, h in heads.values())), 2), "both": len(heads) == 2}
        else:
            base |= {"kind": "line"}
        out.append(base | {"x1": round(a[0], 2), "y1": round(a[1], 2), "x2": round(b[0], 2), "y2": round(b[1], 2)})
        i += 1 + used
    return out
