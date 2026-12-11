"""논문 그림(PDF · SVG)에서 꺼낸 모양을 그림 편집기 레이어로 모으기.

좌표는 편집기와 같이 픽셀(왼쪽 위가 0, 아래로 y 증가). 패스는 절대 좌표 M · L · C · Z 만 쓴 문자열(d).
"""

from dataclasses import dataclass, field

from PIL import Image

from .simplify import recognize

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

    parts: list[str] = field(default_factory=list)
    xs: list[float] = field(default_factory=list)
    ys: list[float] = field(default_factory=list)

    def _pts(self, *pts: tuple[float, float]) -> str:
        for x, y in pts:
            self.xs.append(x)
            self.ys.append(y)
        return " ".join(f"{num(x)} {num(y)}" for x, y in pts)

    def move(self, p):
        self.parts.append("M" + self._pts(p))

    def line(self, p):
        self.parts.append("L" + self._pts(p))

    def curve(self, c1, c2, p):
        self.parts.append("C" + self._pts(c1, c2, p))

    def close(self):
        if self.parts and self.parts[-1] != "Z":
            self.parts.append("Z")

    @property
    def d(self) -> str:
        return " ".join(self.parts)

    def box(self) -> tuple[float, float, float, float]:
        if not self.xs:
            return 0, 0, 0, 0
        return min(self.xs), min(self.ys), max(self.xs) - min(self.xs), max(self.ys) - min(self.ys)


@dataclass
class Collected:
    width: int
    height: int
    dpi: int
    layers: list[dict] = field(default_factory=list)
    images: list[tuple[Image.Image, tuple[float, float, float, float]]] = field(default_factory=list)
    background: str = "#ffffff"
    skipped: int = 0
    truncated: int = 0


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

    def _inside(self, x: float, y: float, w: float, h: float) -> bool:
        """상자가 그림과 겹치는지(조금이라도 걸치면 넣는다)."""
        return x + w >= 0 and y + h >= 0 and x <= self.out.width and y <= self.out.height

    def _push(self, layer: dict) -> None:
        if len(self.out.layers) >= MAX_LAYERS:
            self.out.truncated += 1
            return
        self.out.layers.append(layer)

    def path(self, pb: PathBuilder, stroke: str | None, width: float, fill: str | None, opacity: float, dash: bool) -> None:
        if not pb.parts or (stroke is None and fill is None):
            self.out.skipped += stroke is None and fill is None and bool(pb.parts)
            return
        x, y, w, h = pb.box()
        if not self._inside(x, y, w, h):
            return
        area = self.out.width * self.out.height
        # 그림 전체를 덮는 칠한 네모(바탕)는 레이어 대신 바탕색으로
        if fill and stroke is None and w * h >= area * 0.95 and len(pb.parts) <= 6 and opacity >= 0.99:
            self.out.background = fill
            self._last_small = None
            return
        width = max(0.0, min(500.0, width)) if stroke else 0.0
        style = {"color": stroke or "#000000", "width": round(width, 2), "fill": fill, "opacity": round(max(0, min(1, opacity)), 3), "dash": dash}
        small = max(w, h) <= self.long * SMALL
        last = self._last_small
        if small and last is not None and last["_style"] == style and len(last["d"]) + len(pb.d) < MAX_D:
            last["d"] += " " + pb.d
            self._last_text = None
            return
        d = pb.d
        if len(d) > MAX_D:
            self.out.skipped += 1
            return
        # 흰 바탕 상자(축 안쪽 바탕 등)는 잠가서 누를 때 걸리지 않게
        locked = bool(fill in ("#ffffff",) and stroke is None and w * h >= area * 0.3)
        layer = {"id": self._id(), "name": "", "visible": True, "locked": locked, "kind": "path", "d": d, **style}
        layer["_style"] = style
        self._push(layer)
        self._last_small = layer if small else None
        self._last_text = None

    def text(self, text: str, x: float, y: float, size: float, color: str, rotation: float, opacity: float,
             font: str, bold: bool, italic: bool, advance: float) -> None:
        """(x, y) 는 글자 줄의 왼쪽 위(편집기 기준). advance 는 글자 줄의 폭(이어 붙일 글자를 찾을 때)."""
        text = text.replace("\r", "").replace("\x00", "")
        if not text.strip():
            return
        size = max(TEXT_MIN, min(TEXT_MAX, size))
        if not self._inside(x, y, max(advance, 1), size):
            return
        last = self._last_text
        if last is not None and last["font"] == font and last["bold"] == bold and last["italic"] == italic and last["color"] == color \
                and abs(last["rotation"] - rotation) < 0.5 and abs(last["size"] - size) <= size * 0.08 and rotation == 0 \
                and abs(last["y"] - y) <= size * 0.25 and -size * 0.3 <= x - last["_end"] <= size * 0.8 and len(last["text"]) + len(text) <= 500:
            gap = x - last["_end"]
            last["text"] += (" " if gap > size * 0.15 and not last["text"].endswith(" ") and not text.startswith(" ") else "") + text
            last["_end"] = x + advance
            return
        layer = {"id": self._id(), "name": "", "visible": True, "locked": False, "opacity": round(max(0, min(1, opacity)), 3), "kind": "text",
                 "x": round(x, 2), "y": round(y, 2), "text": text[:500], "size": round(size, 2), "color": color, "bold": bold, "italic": italic,
                 "font": font, "background": None, "rotation": round(rotation, 2)}
        layer["_end"] = x + advance
        self._push(layer)
        self._last_text = layer
        self._last_small = None

    def image(self, image: Image.Image, box: tuple[float, float, float, float]) -> None:
        if self._inside(*box) and box[2] >= 1 and box[3] >= 1:
            self.out.images.append((image, box))
        self._last_small = None
        self._last_text = None

    def finish(self) -> Collected:
        for layer in self.out.layers:
            layer.pop("_style", None)
            layer.pop("_end", None)
            if layer["kind"] == "text":
                layer["text"] = layer["text"].rstrip()  # 끝 빈칸이 있으면 가운데가 어긋난다
        self.out.layers = recognize(self.out.layers)
        return self.out


def font_key(name: str) -> tuple[str, bool, bool]:
    """글꼴 이름 → (편집기 글꼴, 굵게, 기울임)."""
    low = name.lower().split("+", 1)[-1]
    serif = any(k in low for k in ("times", "serif", "roman", "cmr", "cmmi", "cmti", "cmbx", "minion", "garamond", "georgia", "nimbusrom", "stix", "batang", "myungjo"))
    serif = serif and "sans" not in low
    arial = any(k in low for k in ("arial", "helvetica", "liberation sans", "nimbussan", "liberationsans"))
    bold = any(k in low for k in ("bold", "black", "heavy", "semibold", "cmbx"))
    italic = any(k in low for k in ("italic", "oblique", "cmmi", "cmti"))
    return ("serif" if serif else "arial" if arial else "sans"), bold, italic


def base_png(c: Collected) -> bytes:
    """바탕(색 + 그림 속 사진)을 PNG 로. 편집기에서 모양 아래 깔린다."""
    import io

    canvas = Image.new("RGB", (c.width, c.height), c.background)
    for image, (x, y, w, h) in c.images:
        piece = image.convert("RGBA").resize((max(1, round(w)), max(1, round(h))), Image.Resampling.LANCZOS)
        canvas.paste(piece, (round(x), round(y)), piece)
    buf = io.BytesIO()
    canvas.save(buf, format="PNG", dpi=(c.dpi, c.dpi))
    return buf.getvalue()
