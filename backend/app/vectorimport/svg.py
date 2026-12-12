"""SVG 그림에서 선 · 도형 · 글자 · 사진을 꺼내 편집기 레이어로.

- 도형: path · rect · circle · ellipse · line · polyline · polygon(모두 M · L · C · Z 패스로). use 가 가리키는 모양도.
- 모양새: fill · stroke · stroke-width · opacity · 점선. style 속성과 낱개 속성 모두, 부모에서 물려받는 것도.
- 그러데이션은 첫 색으로 칠한다. 글자(text · tspan)는 글자 레이어로, 사진(data: 주소)은 바탕 그림에.
"""

import base64
import io
import re
import xml.etree.ElementTree as ET
from math import atan2, ceil, cos, degrees, hypot, pi, radians, sin, sqrt, tan

from app.vectorimport.shapes import Collected, Collector, Matrix, PathBuilder, font_key, hex_color

TARGET_LONG = 1600
MAX_LONG = 6000
ASCENT = 0.9
MAX_DEPTH = 40
MAX_ELEMENTS = 200_000

NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
SKIP = {"defs", "symbol", "clipPath", "mask", "marker", "style", "title", "desc", "metadata", "pattern", "linearGradient",
        "radialGradient", "filter", "script", "foreignObject"}
INHERITED = ("fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity", "stroke-dasharray", "font-size", "font-family",
             "font-weight", "font-style", "text-anchor", "visibility", "color")
NAMED = {"black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff", "yellow": "#ffff00",
         "cyan": "#00ffff", "magenta": "#ff00ff", "gray": "#808080", "grey": "#808080", "orange": "#ffa500", "purple": "#800080",
         "lime": "#00ff00", "navy": "#000080", "maroon": "#800000", "olive": "#808000", "teal": "#008080", "silver": "#c0c0c0",
         "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9", "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "brown": "#a52a2a",
         "pink": "#ffc0cb", "darkred": "#8b0000", "darkblue": "#00008b", "darkgreen": "#006400", "steelblue": "#4682b4",
         "darkorange": "#ff8c00", "gold": "#ffd700", "skyblue": "#87ceeb", "crimson": "#dc143c", "dimgray": "#696969", "dimgrey": "#696969"}


class SvgInvalid(ValueError):
    """SVG 를 읽을 수 없음."""


def _tag(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _nums(text: str | None) -> list[float]:
    return [float(v) for v in NUM.findall(text or "")]


def _length(text: str | None, default: float = 0.0, ref: float = 0.0) -> float:
    if not text:
        return default
    text = text.strip()
    v = _nums(text)
    if not v:
        return default
    if text.endswith("%"):
        return v[0] * ref / 100
    unit = {"pt": 4 / 3, "pc": 16, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96}
    for key, factor in unit.items():
        if text.endswith(key):
            return v[0] * factor
    return v[0]


def transform(text: str | None) -> Matrix:
    """transform 속성 → Matrix(왼쪽 것이 바깥: 오른쪽부터 먼저 적용)."""
    m = Matrix()
    for name, args in re.findall(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)", text or ""):
        v = _nums(args)
        if name == "matrix" and len(v) == 6:
            t = Matrix(*v)
        elif name == "translate" and v:
            t = Matrix(e=v[0], f=v[1] if len(v) > 1 else 0)
        elif name == "scale" and v:
            t = Matrix(a=v[0], d=v[1] if len(v) > 1 else v[0])
        elif name == "rotate" and v:
            a = radians(v[0])
            t = Matrix(cos(a), sin(a), -sin(a), cos(a))
            if len(v) >= 3:
                t = Matrix(e=-v[1], f=-v[2]).then(t).then(Matrix(e=v[1], f=v[2]))
        elif name == "skewX" and v:
            t = Matrix(c=tan(radians(v[0])))
        elif name == "skewY" and v:
            t = Matrix(b=tan(radians(v[0])))
        else:
            continue
        m = t.then(m)
    return m


def _arc(p0, rx, ry, phi, large, sweep, p1):
    """SVG 호 → 3차 베지어 조각들 [(c1, c2, p)] (SVG 규격 부록 F.6)."""
    if rx == 0 or ry == 0 or p0 == p1:
        return [(p0, p1, p1)]
    rx, ry = abs(rx), abs(ry)
    cp, sp = cos(radians(phi)), sin(radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * sqrt(lam), ry * sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    co = sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cx1, cy1 = co * rx * y1 / ry, -co * ry * x1 / rx
    cx, cy = cp * cx1 - sp * cy1 + (p0[0] + p1[0]) / 2, sp * cx1 + cp * cy1 + (p0[1] + p1[1]) / 2

    def ang(ux, uy, vx, vy):
        a = atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
    dt = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
    if not sweep and dt > 0:
        dt -= 2 * pi
    elif sweep and dt < 0:
        dt += 2 * pi
    n = max(1, ceil(abs(dt) / (pi / 2)))
    step = dt / n
    k = 4 / 3 * tan(step / 4)
    out = []

    def point(t):
        x, y = rx * cos(t), ry * sin(t)
        return cp * x - sp * y + cx, sp * x + cp * y + cy

    def deriv(t):
        x, y = -rx * sin(t), ry * cos(t)
        return cp * x - sp * y, sp * x + cp * y

    for i in range(n):
        a, b = t1 + i * step, t1 + (i + 1) * step
        pa, pb = point(a), point(b)
        da, db = deriv(a), deriv(b)
        out.append(((pa[0] + k * da[0], pa[1] + k * da[1]), (pb[0] - k * db[0], pb[1] - k * db[1]), pb))
    return out


def path_d(d: str) -> list[tuple]:
    """SVG d(모든 명령) → [("M", p) | ("L", p) | ("C", c1, c2, p) | ("Z",)] 절대 좌표."""
    tokens = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d or "")
    out: list[tuple] = []
    i, cmd = 0, None
    cur = start = (0.0, 0.0)
    last_c = last_q = None

    def take(n):
        nonlocal i
        vals = tokens[i:i + n]
        if len(vals) < n or any(v.isalpha() for v in vals):
            raise SvgInvalid("bad path")
        i += n
        return [float(v) for v in vals]

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                out.append(("Z",))
                cur = start
                last_c = last_q = None
                continue
        elif cmd is None:
            raise SvgInvalid("bad path")
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = cur if rel else (0.0, 0.0)
        if c == "M":
            x, y = take(2)
            cur = start = (ox + x, oy + y)
            out.append(("M", cur))
            cmd = "l" if rel else "L"
            last_c = last_q = None
        elif c == "L":
            x, y = take(2)
            cur = (ox + x, oy + y)
            out.append(("L", cur))
            last_c = last_q = None
        elif c == "H":
            (x,) = take(1)
            cur = ((cur[0] if rel else 0) + x, cur[1])
            out.append(("L", cur))
            last_c = last_q = None
        elif c == "V":
            (y,) = take(1)
            cur = (cur[0], (cur[1] if rel else 0) + y)
            out.append(("L", cur))
            last_c = last_q = None
        elif c == "C":
            v = take(6)
            c1, c2, p = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3]), (ox + v[4], oy + v[5])
            out.append(("C", c1, c2, p))
            cur, last_c, last_q = p, c2, None
        elif c == "S":
            v = take(4)
            c1 = (2 * cur[0] - last_c[0], 2 * cur[1] - last_c[1]) if last_c else cur
            c2, p = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3])
            out.append(("C", c1, c2, p))
            cur, last_c, last_q = p, c2, None
        elif c in "QT":
            if c == "Q":
                v = take(4)
                q, p = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3])
            else:
                v = take(2)
                q = (2 * cur[0] - last_q[0], 2 * cur[1] - last_q[1]) if last_q else cur
                p = (ox + v[0], oy + v[1])
            c1 = (cur[0] + 2 / 3 * (q[0] - cur[0]), cur[1] + 2 / 3 * (q[1] - cur[1]))
            c2 = (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1]))
            out.append(("C", c1, c2, p))
            cur, last_q, last_c = p, q, None
        elif c == "A":
            v = take(7)
            p = (ox + v[5], oy + v[6])
            for c1, c2, q in _arc(cur, v[0], v[1], v[2], bool(v[3]), bool(v[4]), p):
                out.append(("C", c1, c2, q))
            cur = p
            last_c = last_q = None
        else:
            raise SvgInvalid("bad path")
    return out


def _ellipse(cx, cy, rx, ry) -> list[tuple]:
    k = 0.5522847498
    return [("M", (cx + rx, cy)),
            ("C", (cx + rx, cy + ry * k), (cx + rx * k, cy + ry), (cx, cy + ry)),
            ("C", (cx - rx * k, cy + ry), (cx - rx, cy + ry * k), (cx - rx, cy)),
            ("C", (cx - rx, cy - ry * k), (cx - rx * k, cy - ry), (cx, cy - ry)),
            ("C", (cx + rx * k, cy - ry), (cx + rx, cy - ry * k), (cx + rx, cy)), ("Z",)]


def _style(el, parent: dict) -> dict:
    own: dict[str, str] = {}
    for key in (*INHERITED, "opacity", "display"):
        if el.get(key) is not None:
            own[key] = el.get(key).strip()
    for part in (el.get("style") or "").split(";"):
        if ":" in part:
            key, value = part.split(":", 1)
            own[key.strip()] = value.strip().removesuffix("!important").strip()
    style = {k: v for k, v in parent.items() if k in INHERITED}
    style.update({k: v for k, v in own.items() if v != "inherit"})
    style["_opacity"] = parent.get("_opacity", 1.0) * _float(own.get("opacity"), 1.0)
    style["display"] = own.get("display", "")
    return style


def _float(text, default):
    v = _nums(text)
    return v[0] if v else default


class _Reader:
    def __init__(self, root, col: Collector, base: Matrix):
        self.col = col
        self.ids = {el.get("id"): el for el in root.iter() if el.get("id")}
        self.base = base
        self.count = 0

    def color(self, value: str | None, style: dict) -> str | None:
        if value is None:
            return None
        v = value.strip().lower()
        if v in ("none", "transparent", ""):
            return None
        if v == "currentcolor":
            return self.color(style.get("color", "black"), {})
        if v.startswith("url("):
            ref = self.ids.get(v[4:].split(")")[0].strip().strip("'\"").lstrip("#"))
            stops = [el for el in ref.iter() if _tag(el) == "stop"] if ref is not None else []
            if not stops and ref is not None:  # xlink:href 로 다른 그러데이션의 색을 씀
                href = ref.get("href") or ref.get("{http://www.w3.org/1999/xlink}href") or ""
                other = self.ids.get(href.lstrip("#"))
                stops = [el for el in other.iter() if _tag(el) == "stop"] if other is not None else []
            if stops:
                s = _style(stops[0], {})
                return self.color(s.get("stop-color") or stops[0].get("stop-color") or "black", {})
            fallback = v.split(")", 1)[1].strip()
            return self.color(fallback, style) if fallback else "#808080"
        if v.startswith("#"):
            h = v[1:]
            if len(h) in (3, 4):
                h = "".join(ch * 2 for ch in h[:3])
            if len(h) >= 6 and re.fullmatch(r"[0-9a-f]{6}", h[:6]):
                return "#" + h[:6]
            return None
        if v.startswith("rgb"):
            parts = re.findall(r"[-+]?\d*\.?\d+%?", v)[:3]
            if len(parts) == 3:
                return hex_color(*((float(p[:-1]) * 2.55 if p.endswith("%") else float(p)) for p in parts))
            return None
        return NAMED.get(v, "#000000")

    def walk(self, el, m: Matrix, parent: dict, depth: int, via_use: bool = False) -> None:
        self.count += 1
        if depth > MAX_DEPTH or self.count > MAX_ELEMENTS:
            return
        tag = _tag(el)
        if tag in SKIP and not (via_use and tag == "symbol"):
            return
        style = _style(el, parent)
        if style.get("display") == "none":
            return
        m = transform(el.get("transform")).then(m)
        if tag in ("svg", "g", "a", "switch", "symbol") or (tag == "svg" and depth > 0):
            if tag == "svg" and depth > 0:
                m = Matrix(e=_length(el.get("x")), f=_length(el.get("y"))).then(m)
            for child in el:
                self.walk(child, m, style, depth + 1)
            return
        if tag == "use":
            href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href") or ""
            target = self.ids.get(href.lstrip("#"))
            if target is not None and target is not el:
                m2 = Matrix(e=_length(el.get("x")), f=_length(el.get("y"))).then(m)
                self.walk(target, m2, style, depth + 1, via_use=True)
            return
        if tag == "text":
            self.text(el, m, style)
            return
        if tag == "image":
            self.image(el, m, style["_opacity"])
            return
        segs = self.shape(tag, el)
        if segs:
            self.emit(segs, m, style)

    def shape(self, tag: str, el) -> list[tuple] | None:
        g = lambda k: _length(el.get(k))  # noqa: E731
        if tag == "path":
            try:
                return path_d(el.get("d") or "")
            except SvgInvalid:
                self.col.out.skipped += 1
                return None
        if tag == "rect":
            x, y, w, h = g("x"), g("y"), g("width"), g("height")
            if w <= 0 or h <= 0:
                return None
            rx = _length(el.get("rx") or el.get("ry"))
            ry = _length(el.get("ry") or el.get("rx"))
            rx, ry = min(rx, w / 2), min(ry, h / 2)
            if rx > 0 and ry > 0:
                k = 0.5522847498
                return [("M", (x + rx, y)), ("L", (x + w - rx, y)), ("C", (x + w - rx + rx * k, y), (x + w, y + ry - ry * k), (x + w, y + ry)),
                        ("L", (x + w, y + h - ry)), ("C", (x + w, y + h - ry + ry * k), (x + w - rx + rx * k, y + h), (x + w - rx, y + h)),
                        ("L", (x + rx, y + h)), ("C", (x + rx - rx * k, y + h), (x, y + h - ry + ry * k), (x, y + h - ry)),
                        ("L", (x, y + ry)), ("C", (x, y + ry - ry * k), (x + rx - rx * k, y), (x + rx, y)), ("Z",)]
            return [("M", (x, y)), ("L", (x + w, y)), ("L", (x + w, y + h)), ("L", (x, y + h)), ("Z",)]
        if tag == "circle":
            r = g("r")
            return _ellipse(g("cx"), g("cy"), r, r) if r > 0 else None
        if tag == "ellipse":
            rx, ry = g("rx"), g("ry")
            return _ellipse(g("cx"), g("cy"), rx, ry) if rx > 0 and ry > 0 else None
        if tag == "line":
            return [("M", (g("x1"), g("y1"))), ("L", (g("x2"), g("y2")))]
        if tag in ("polyline", "polygon"):
            v = _nums(el.get("points"))
            pts = list(zip(v[0::2], v[1::2]))
            if len(pts) < 2:
                return None
            segs = [("M", pts[0])] + [("L", p) for p in pts[1:]]
            return segs + [("Z",)] if tag == "polygon" else segs
        return None

    def emit(self, segs: list[tuple], m: Matrix, style: dict) -> None:
        if style.get("visibility") in ("hidden", "collapse"):
            return
        pb = PathBuilder()
        for seg in segs:
            if seg[0] == "M":
                pb.move(m.apply(*seg[1]))
            elif seg[0] == "L":
                pb.line(m.apply(*seg[1]))
            elif seg[0] == "C":
                pb.curve(m.apply(*seg[1]), m.apply(*seg[2]), m.apply(*seg[3]))
            else:
                pb.close()
        fill = self.color(style.get("fill", "black"), style)
        stroke = self.color(style.get("stroke"), style)
        fo, so = _float(style.get("fill-opacity"), 1.0), _float(style.get("stroke-opacity"), 1.0)
        opacity = style["_opacity"] * max(fo if fill else 0, so if stroke else 0)
        width = _length(style.get("stroke-width"), 1.0) * m.scale()
        dash = (style.get("stroke-dasharray") or "none").strip() not in ("none", "", "0")
        self.col.path(pb, stroke, width, fill, opacity, dash)

    def text(self, el, m: Matrix, style: dict) -> None:
        pieces = [el.text or ""]
        for child in el:
            pieces.append(child.text or "")
            pieces.append(child.tail or "")
        text = " ".join(" ".join(pieces).split())
        if not text:
            return
        x, y = _length(el.get("x")), _length(el.get("y"))
        first = next(iter(el), None)
        if not el.get("x") and first is not None and first.get("x"):
            x, y = _length(first.get("x")), _length(first.get("y"))
        size0 = _length(style.get("font-size"), 16.0)
        size = size0 * hypot(m.c, m.d)
        if size <= 0:
            return
        rotation = degrees(atan2(m.b, m.a))
        rotation = 0.0 if abs(rotation) < 0.5 else rotation
        ox, oy = m.apply(x, y)
        ux, uy = -m.c / hypot(m.c, m.d), -m.d / hypot(m.c, m.d)
        bx, by = m.a / (hypot(m.a, m.b) or 1), m.b / (hypot(m.a, m.b) or 1)
        advance = len(text) * 0.55 * size
        anchor = style.get("text-anchor", "start")
        shift = advance / 2 if anchor == "middle" else advance if anchor == "end" else 0
        ox, oy = ox - bx * shift, oy - by * shift
        family = (style.get("font-family") or "").lower()
        font, bold, italic = font_key(family)
        weight = style.get("font-weight", "")
        bold = bold or weight in ("bold", "bolder") or (weight.isdigit() and int(weight) >= 600)
        italic = italic or style.get("font-style") in ("italic", "oblique")
        fill = self.color(style.get("fill", "black"), style) or "#000000"
        opacity = style["_opacity"] * _float(style.get("fill-opacity"), 1.0)
        self.col.text(text, ox + ux * ASCENT * size, oy + uy * ASCENT * size, size, fill, rotation, opacity, font, bold, italic, advance)

    def image(self, el, m: Matrix, opacity: float) -> None:
        href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href") or ""
        match = re.match(r"data:image/(png|jpe?g|gif|webp);base64,(.*)", href.strip(), re.S)
        if not match:
            self.col.out.skipped += 1
            return
        from PIL import Image

        try:
            Image.MAX_IMAGE_PIXELS = 50_000_000
            image = Image.open(io.BytesIO(base64.b64decode(re.sub(r"\s", "", match.group(2))))).convert("RGBA")
        except Exception:  # noqa: BLE001
            self.col.out.skipped += 1
            return
        x, y = _length(el.get("x")), _length(el.get("y"))
        w, h = _length(el.get("width"), image.width), _length(el.get("height"), image.height)
        pts = [m.apply(px, py) for px, py in ((x, y), (x + w, y), (x, y + h), (x + w, y + h))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
        if (m.b, m.c) != (0, 0) or m.a < 0 or m.d < 0:  # 돌리거나 뒤집은 사진(matplotlib 은 늘 뒤집어 넣는다)은 펴서
            image = _warp(image, m, (x, y, w, h), (min(xs), min(ys), bw, bh))
            if image is None:
                self.col.out.skipped += 1
                return
        self.col.image(image, (min(xs), min(ys), bw, bh), opacity=opacity)


def _warp(image, m: Matrix, place: tuple[float, float, float, float], box: tuple[float, float, float, float]):
    """변환(m)을 적용한 사진을 감싸는 네모 크기로(빈 곳은 투명)."""
    from PIL import Image

    det = m.a * m.d - m.b * m.c
    x, y, w, h = place
    left, top, bw, bh = box
    if abs(det) < 1e-9 or bw < 1 or bh < 1:
        return None
    out = (min(6000, round(bw)), min(6000, round(bh)))
    sx, sy = bw / out[0], bh / out[1]
    kx, ky = image.width / w, image.height / h

    # 결과 픽셀 (u, v) → 그림 좌표 (left + u·sx, top + v·sy) → m 의 반대 → 사진 픽셀
    def back(u: float, v: float) -> tuple[float, float]:
        px, py = left + u * sx - m.e, top + v * sy - m.f
        return ((m.d * px - m.c * py) / det - x) * kx, ((m.a * py - m.b * px) / det - y) * ky

    (c, f), (cx, fx), (cy, fy) = back(0, 0), back(1, 0), back(0, 1)
    return image.transform(out, Image.Transform.AFFINE, (cx - c, cy - c, c, fx - f, fy - f, f), Image.Resampling.BICUBIC)


def extract(data: bytes) -> Collected:
    """SVG 바이트 → 레이어. 긴 변이 TARGET_LONG 픽셀 이상이 되게 키운다."""
    if b"<!ENTITY" in data[:4096].upper():
        raise SvgInvalid("entities are not allowed")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise SvgInvalid(str(exc)) from exc
    if _tag(root) != "svg":
        raise SvgInvalid("not an svg")
    vb = _nums(root.get("viewBox"))
    width = _length(root.get("width"), 0)
    height = _length(root.get("height"), 0)
    if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
        vx, vy, vw, vh = vb
    else:
        vx, vy, vw, vh = 0, 0, width or 800, height or 600
    long = max(vw, vh)
    s = min(max(TARGET_LONG / long, 1.0), MAX_LONG / long)
    col = Collector(vw * s, vh * s, 300)
    reader = _Reader(root, col, Matrix())
    base = Matrix(e=-vx, f=-vy).then(Matrix(a=s, d=s))
    style = _style(root, {})
    for child in root:
        reader.walk(child, base, style, 1)
    return col.finish()
