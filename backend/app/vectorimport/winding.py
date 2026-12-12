"""패스 조각 다루기: 칠하는 방향 맞추기(구멍 지키기), 네모로 자르기.

편집기(SVG)와 내보내기(matplotlib)는 감긴 수가 0 이 아닌 곳을 칠한다(nonzero). 여러 도형을 한 패스로 묶거나
PDF 의 짝홀 규칙(even-odd) 도형을 그대로 옮기면 겹친 곳이 하얗게 뚫리므로, 바깥은 +, 구멍은 - 로 방향을 맞춘다.
"""

Point = tuple[float, float]
Segment = tuple[str, list[Point]]  # ("M" | "L" | "C" | "Z", 점들)
Box = tuple[float, float, float, float]  # (왼, 위, 오른, 아래)

MAX_SUBPATHS = 400  # 이보다 많으면 안팎 계산을 하지 않는다(느림)


def split(segs: list[Segment]) -> list[list[Segment]]:
    out: list[list[Segment]] = []
    for seg in segs:
        if seg[0] == "M" or not out:
            out.append([])
        out[-1].append(seg)
    return [s for s in out if len(s) > 1]


def polygon(sub: list[Segment]) -> list[Point]:
    """조각의 꼭짓점(곡선은 조절점까지 넣은 어림)."""
    return [p for _, pts in sub for p in pts]


def area(sub: list[Segment]) -> float:
    pts = polygon(sub)
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1], strict=True)) / 2


def reverse(sub: list[Segment]) -> list[Segment]:
    """같은 모양을 반대 방향으로."""
    closed = sub[-1][0] == "Z"
    body = [s for s in sub if s[0] != "Z"]
    out: list[Segment] = [("M", [body[-1][1][-1]])]
    for i in range(len(body) - 1, 0, -1):
        cmd, pts = body[i]
        before = body[i - 1][1][-1]
        out.append(("C", [pts[1], pts[0], before]) if cmd == "C" else ("L", [before]))
    return [*out, ("Z", [])] if closed else out


def inside(p: Point, poly: list[Point]) -> bool:
    x, y = p
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def orient(segs: list[Segment], evenodd: bool) -> list[Segment]:
    """칠한 모양이 그대로이면서 감긴 수가 0 이상이 되게(여러 도형을 한 패스로 이어도 겹친 곳이 뚫리지 않음)."""
    subs = split(segs)
    if not subs:
        return segs
    if evenodd and 1 < len(subs) <= MAX_SUBPATHS:
        polys = [polygon(s) for s in subs]
        for i, sub in enumerate(subs):
            depth = sum(1 for j, poly in enumerate(polys) if j != i and inside(polys[i][0], poly))
            if (area(sub) > 0) == bool(depth % 2):
                subs[i] = reverse(sub)
    elif area(max(subs, key=lambda s: abs(area(s)))) < 0:
        subs = [reverse(s) for s in subs]
    return [seg for s in subs for seg in s]


def _cut(a: Point, b: Point, box: Box) -> tuple[Point, Point] | None:
    """선분에서 네모 안에 있는 부분(Liang–Barsky)."""
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - box[0]), (dx, box[2] - a[0]), (-dy, a[1] - box[1]), (dy, box[3] - a[1])):
        if p == 0:
            if q < 0:
                return None
        elif p < 0:
            t0 = max(t0, q / p)
        else:
            t1 = min(t1, q / p)
    if t0 > t1:
        return None
    return (a[0] + dx * t0, a[1] + dy * t0), (a[0] + dx * t1, a[1] + dy * t1)


def clip_lines(segs: list[Segment], box: Box) -> list[Segment]:
    """꺾은선(L 만)을 네모 안쪽만 남긴다."""
    out: list[Segment] = []
    for sub in split(segs):
        pts = polygon(sub)
        if sub[-1][0] == "Z":
            pts = [*pts, pts[0]]
        end = None
        for a, b in zip(pts, pts[1:], strict=False):
            part = _cut(a, b, box)
            if part is None:
                end = None
                continue
            if end != part[0]:
                out.append(("M", [part[0]]))
            out.append(("L", [part[1]]))
            end = part[1]
    return out


def clip_polygon(sub: list[Segment], box: Box) -> list[Segment]:
    """칠한 다각형(L 만)을 네모 안쪽만 남긴다(Sutherland–Hodgman)."""
    pts = polygon(sub)
    for axis, limit, keep_less in ((0, box[0], False), (0, box[2], True), (1, box[1], False), (1, box[3], True)):
        def ok(p: Point, axis=axis, limit=limit, keep_less=keep_less) -> bool:
            return p[axis] <= limit if keep_less else p[axis] >= limit

        out: list[Point] = []
        for a, b in zip(pts, pts[1:] + pts[:1], strict=True):
            if ok(a):
                out.append(a)
            if ok(a) != ok(b):
                t = (limit - a[axis]) / (b[axis] - a[axis])
                out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        pts = out
        if not pts:
            return []
    return [("M", [pts[0]]), *(("L", [p]) for p in pts[1:]), ("Z", [])]


def flatten(segs: list[Segment], step: float = 4.0) -> list[Segment]:
    """곡선을 짧은 직선으로(자르기 전에). step 은 직선 하나의 어림 길이."""
    out: list[Segment] = []
    last: Point = (0.0, 0.0)
    for cmd, pts in segs:
        if cmd == "C":
            (x0, y0), (x1, y1), (x2, y2), (x3, y3) = last, *pts
            length = abs(x1 - x0) + abs(y1 - y0) + abs(x2 - x1) + abs(y2 - y1) + abs(x3 - x2) + abs(y3 - y2)
            n = max(4, min(60, round(length / step)))
            for i in range(1, n + 1):
                t = i / n
                u = 1 - t
                a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
                out.append(("L", [(a * x0 + b * x1 + c * x2 + d * x3, a * y0 + b * y1 + c * y2 + d * y3)]))
        else:
            out.append((cmd, pts))
        if pts:
            last = pts[-1]
    return out
