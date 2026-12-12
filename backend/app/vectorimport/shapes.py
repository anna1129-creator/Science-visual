"""논문 그림(PDF · SVG)에서 꺼낸 모양을 그림 편집기 레이어로 모으기.

좌표는 편집기와 같이 픽셀(왼쪽 위가 0, 아래로 y 증가). 패스는 절대 좌표 M · L · C · Z 만 쓴 문자열(d).
"""

import io
import re
from dataclasses import dataclass, field
from math import cos, radians, sin

from PIL import Image

from .simplify import recognize
from .winding import Segment, orient

MAX_LAYERS = 3000
MAX_D = 100_000
SMALL = 0.03  # 긴 변의 3% 보다 작은 같은 모양새 패스(점 · 눈금)는 한 레이어로 묶는다
TEXT_MIN, TEXT_MAX = 4.0, 2000.0


@dataclass(frozen=True)
class Matrix:
    """2D 변환 (x, y) → (a x + c y + e, b x + d y + f). PDF · SVG 와 같은 순서."""

    a: float = 1
    b: float = 0
    c: float = 0
    d: float = 1
    e: float = 0
    f: float = 0

    def then(self, other: "Matrix") -> "Matrix":
        """self 를 먼저, 그다음 other."""
        o = other
        return Matrix(self.a * o.a + self.b * o.c, self.a * o.b + self.b * o.d, self.c * o.a + self.d * o.c, self.c * o.b + self.d * o.d,
                      self.e * o.a + self.f * o.c + o.e, self.e * o.b + self.f * o.d + o.f)

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f

    def scale(self) -> float:
        """선 굵기 · 글자 크기에 곱할 평균 배율."""
        return abs(self.a * self.d - self.b * self.c) ** 0.5


def num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def hex_color(r: float, g: float, b: float) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, round(v))) for v in (r, g, b)))


@dataclass
class PathBuilder:
    """절대 좌표 패스(d) 만들기 + 상자."""

    segs: list[Segment] = field(default_factory=list)

    def move(self, p):
        self.segs.append(("M", [p]))

    def line(self, p):
        self.segs.append(("L", [p]))

    def curve(self, c1, c2, p):
        self.segs.append(("C", [c1, c2, p]))

    def close(self):
        if self.segs and self.segs[-1][0] != "Z":
            self.segs.append(("Z", []))

    @property
    def d(self) -> str:
        return " ".join(cmd + " ".join(f"{num(x)} {num(y)}" for x, y in pts) for cmd, pts in self.segs)

    def box(self) -> tuple[float, float, float, float]:
        xs = [p[0] for _, pts in self.segs for p in pts]
        ys = [p[1] for _, pts in self.segs for p in pts]
        if not xs:
            return 0, 0, 0, 0
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


@dataclass
class Collected:
    width: int
    height: int
    dpi: int
    layers: list[dict] = field(default_factory=list)  # kind "image" 는 src 대신 png(바이트)를 들고 있다
    images: list[tuple[Image.Image, tuple[float, float, float, float]]] = field(default_factory=list)  # 바탕에 까는 전체 사진
    background: str = "#ffffff"
    skipped: int = 0  # 읽지 못한 요소
    truncated: int = 0  # 너무 많아서 넣지 못한 요소
    traced: int = 0  # 어떤 글자인지 몰라 모양으로 가져온 글자
    points: int = 0  # 너무 많아 그림 한 장으로 만든 작은 모양


class Collector:
    """꺼낸 모양을 순서대로 받아 레이어로. 그림 밖 모양은 버리고, 작은 같은 모양새 패스는 묶는다."""

    def __init__(self, width: float, height: float, dpi: int):
        self.out = Collected(width=max(1, round(width)), height=max(1, round(height)), dpi=dpi)
        self.long = max(width, height)
        self._n = 0
        self._last_small: dict | None = None
        self._last_text: dict | None = None

    def _id(self) -> str:
        self._n += 1
        return f"v{self._n}"

    def new_group(self) -> str:
        self._n += 1
        return f"g-v{self._n}"

    def mark(self) -> tuple:
        """여기까지의 상태(되돌릴 때)."""
        return len(self.out.layers), self._n, self.out.background, self.out.skipped, self.out.truncated

    def rollback(self, mark: tuple) -> None:
        """mark 뒤에 넣은 레이어를 없던 일로(작은 패스를 이어 붙인 레이어는 mark 전에 끊어 둔다)."""
        count, self._n, self.out.background, self.out.skipped, self.out.truncated = mark
        del self.out.layers[count:]
        self.cut()

    def cut(self) -> None:
        """다음 모양을 앞 레이어에 이어 붙이지 않게."""
        self._last_small = None
        self._last_text = None

    def _inside(self, x: float, y: float, w: float, h: float) -> bool:
        """상자가 그림과 겹치는지(조금이라도 걸치면 넣는다)."""
        return x + w >= 0 and y + h >= 0 and x <= self.out.width and y <= self.out.height

    def _push(self, layer: dict) -> None:
        if len(self.out.layers) >= MAX_LAYERS:
            self.out.truncated += 1
            return
        self.out.layers.append(layer)

    def _touches(self, box: tuple[float, float, float, float], add_to: dict) -> bool:
        """작은 상자가 이미 묶은 상자와 닿는지. 안 닿으면 묶은 것으로 적어 둔다(격자로 빠르게)."""
        step = self.long * SMALL + 1
        x, y, w, h = box
        cells = [(i, j) for i in range(int(x // step), int((x + w) // step) + 1) for j in range(int(y // step), int((y + h) // step) + 1)]
        for c in cells:
            for bx, by, bw, bh in add_to.get(c, ()):
                if x <= bx + bw and bx <= x + w and y <= by + bh and by <= y + h:
                    return True
        for c in cells:
            add_to.setdefault(c, []).append(box)
        return False

    def path(self, pb: PathBuilder, stroke: str | None, width: float, fill: str | None, opacity: float, dash: bool, evenodd: bool = False) -> None:
        if not pb.segs or (stroke is None and fill is None):
            self.out.skipped += stroke is None and fill is None and bool(pb.segs)
            return
        x, y, w, h = pb.box()
        if opacity < 0.004 or not self._inside(x, y, w, h):
            return
        area = self.out.width * self.out.height
        # 그림 전체를 덮는 칠한 네모(바탕)는 레이어 대신 바탕색으로
        if fill and stroke is None and w * h >= area * 0.95 and len(pb.segs) <= 6 and opacity >= 0.99 and not self.out.layers:
            self.out.background = fill
            self.cut()
            return
        if fill:
            pb = PathBuilder(orient(pb.segs, evenodd))
        width = max(0.0, min(500.0, width)) if stroke else 0.0
        style = {"color": stroke or "#000000", "width": round(width, 2), "fill": fill, "opacity": round(max(0, min(1, opacity)), 3), "dash": dash}
        small = max(w, h) <= self.long * SMALL
        last = self._last_small
        d = pb.d
        # 비치는 색이나 테두리가 있는 점은 겹치면 겹친 자국이 보여야 하므로, 닿지 않을 때만 한 레이어로 묶는다
        apart = style["opacity"] < 0.99 or (stroke is not None and fill is not None and stroke != fill)
        pad = width / 2
        box = (x - pad, y - pad, w + width, h + width)
        if small and last is not None and last["_style"] == style and len(last["d"]) + len(d) < MAX_D and not (apart and self._touches(box, last["_boxes"])):
            last["d"] += " " + d
            self._last_text = None
            return
        if len(d) > MAX_D:
            self.out.skipped += 1
            return
        # 흰 바탕 상자(축 안쪽 바탕 등)는 잠가서 누를 때 걸리지 않게
        locked = bool(fill in ("#ffffff",) and stroke is None and w * h >= area * 0.3)
        layer = {"id": self._id(), "name": "", "visible": True, "locked": locked, "kind": "path", "d": d, **style}
        layer["_style"] = style
        layer["_boxes"] = {}
        if small and apart:
            self._touches(box, layer["_boxes"])
        self._push(layer)
        self._last_small = layer if small else None
        self._last_text = None

    def text(self, text: str, x: float, y: float, size: float, color: str, rotation: float, opacity: float,
             font: str, bold: bool, italic: bool, advance: float) -> None:
        """(x, y) 는 글자 줄의 왼쪽 위(편집기 기준). advance 는 글자 줄의 폭(이어 붙일 글자를 찾을 때)."""
        text = text.replace("\r", "").replace("\x00", "")
        if not text.strip() or opacity < 0.004:
            return
        size = max(TEXT_MIN, min(TEXT_MAX, size))
        if not self._inside(x, y, max(advance, 1), size):
            return
        last = self._last_text
        along = across = 0.0
        if last is not None:  # 앞 글자 줄의 방향으로 간 거리 · 벗어난 거리
            a = radians(last["rotation"])
            dx, dy = x - last["x"], y - last["y"]
            along, across = dx * cos(a) + dy * sin(a), dy * cos(a) - dx * sin(a)
        if last is not None and last["font"] == font and last["bold"] == bold and last["italic"] == italic and last["color"] == color \
                and abs(last["rotation"] - rotation) < 0.5 and abs(last["size"] - size) <= size * 0.08 and last["opacity"] == round(opacity, 3) \
                and abs(across) <= size * 0.12 and -size * 0.3 <= along - last["_end"] <= size * 0.8 and len(last["text"]) + len(text) <= 500:
            gap = along - last["_end"]
            last["text"] += (" " if gap > size * 0.15 and not last["text"].endswith(" ") and not text.startswith(" ") else "") + text
            last["_end"] = along + advance
            return
        layer = {"id": self._id(), "name": "", "visible": True, "locked": False, "opacity": round(max(0, min(1, opacity)), 3), "kind": "text",
                 "x": round(x, 2), "y": round(y, 2), "text": text[:500], "size": round(size, 2), "color": color, "bold": bold, "italic": italic,
                 "font": font, "background": None, "rotation": round(rotation, 2)}
        layer["_end"] = advance
        self._push(layer)
        self._last_text = layer
        self._last_small = None

    def image(self, image: Image.Image, box: tuple[float, float, float, float], role: str = "photo", opacity: float = 1) -> None:
        """사진 · 그림 조각. 그린 순서를 지키려고 레이어로 넣고, 그림 전체를 덮는 첫 사진(스캔한 쪽)만 바탕으로."""
        x, y, w, h = box
        self.cut()
        if not self._inside(*box) or w < 1 or h < 1:
            return
        if not self.out.layers and opacity >= 0.99 and max(0, min(x + w, self.out.width) - max(x, 0)) * max(0, min(y + h, self.out.height) - max(y, 0)) >= self.out.width * self.out.height * 0.9:
            self.out.images.append((image, box))
            return
        # 화면보다 큰 사진은 2배까지만(문서가 무거워지지 않게)
        limit = (max(1, round(w * 2)), max(1, round(h * 2)))
        if image.width > limit[0] and image.height > limit[1]:
            image = image.resize(limit, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        self._push({"id": self._id(), "name": "", "visible": True, "locked": False, "opacity": round(max(0, min(1, opacity)), 3), "kind": "image", "role": role,
                    "x": round(x, 2), "y": round(y, 2), "w": round(w, 2), "h": round(h, 2), "png": buf.getvalue()})

    def finish(self) -> Collected:
        for layer in self.out.layers:
            layer.pop("_style", None)
            layer.pop("_boxes", None)
            layer.pop("_end", None)
            if layer["kind"] == "text":
                layer["text"] = layer["text"].rstrip()  # 끝 빈칸이 있으면 가운데가 어긋난다
        self.out.layers = recognize(self.out.layers)
        return self.out


SERIF = ("times", "serif", "cmr", "cmmi", "cmti", "cmbx", "minion", "garamond", "georgia", "nimbusrom", "stix", "batang", "myungjo", "palatino", "cambria",
         "bookman", "century", "harding", "charter", "utopia", "libertine", "caslon", "baskerville", "didot", "bodoni")
SANS = ("sans", "helvetica", "arial", "univers", "frutiger", "myriad", "calibri", "gothic", "futura", "gill", "optima", "segoe", "roboto", "lato", "inter", "graphik")
WIDE = ("dejavu", "verdana", "bitstream", "tahoma")  # 화면 · 내보내기의 DejaVu Sans 와 폭이 비슷한 글꼴


def font_key(name: str, serif_flag: bool = False) -> tuple[str, bool, bool]:
    """글꼴 이름(과 PDF 의 세리프 표시) → (편집기 글꼴, 굵게, 기울임). 'Roman' 은 '기울이지 않은 꼴' 이란 뜻이라 세리프 근거가 못 된다."""
    low = name.lower().split("+", 1)[-1]
    known_sans = any(k in low for k in SANS)
    serif = not known_sans and (serif_flag or any(k in low for k in SERIF))
    key = "serif" if serif else "sans" if any(k in low for k in WIDE) else "arial"
    bold = any(k in low for k in ("bold", "black", "heavy", "demi", "cmbx")) or re.search(r"[-_ ]?blk\b|-bd\b", low) is not None
    italic = any(k in low for k in ("italic", "oblique", "cmmi", "cmti")) or re.search(r"[-_](it|obl)\b", low) is not None
    return key, bold, italic


def base_png(c: Collected) -> bytes:
    """바탕(색 + 그림 속 사진)을 PNG 로. 편집기에서 모양 아래 깔린다."""
    canvas = Image.new("RGB", (c.width, c.height), c.background)
    for image, (x, y, w, h) in c.images:
        piece = image.convert("RGBA").resize((max(1, round(w)), max(1, round(h))), Image.Resampling.LANCZOS)
        canvas.paste(piece, (round(x), round(y)), piece)
    buf = io.BytesIO()
    canvas.save(buf, format="PNG", dpi=(c.dpi, c.dpi))
    return buf.getvalue()
