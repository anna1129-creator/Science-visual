"""PDF 글자를 글자마다 읽기: 실제 자리 · 글자 코드가 없는 기호 · 줄 끝 하이픈.

글자 덩어리 하나에 멀리 떨어진 낱말이 같이 들어 있기도 하고("Encoder        Decoder"), 합친 글자(fi)나 수식 기호는
어떤 글자인지 파일에 적혀 있지 않기도 하다. 떨어진 낱말은 나누고, 모르는 글자는 추측하지 않고 모양으로 가져온다.
"""

import ctypes
import re
import unicodedata
from dataclasses import dataclass

from .shapes import font_key

LIGATURES = ("fi", "fl", "ffi", "ff", "ffl")
FAR = 1.6  # 앞 글자 시작점에서 이만큼(× 글자 크기) 넘게 떨어지면 다른 글자 줄


@dataclass
class Char:
    text: str
    x: float  # 밑줄 위 시작점(쪽 좌표)
    y: float
    box: tuple[float, float, float, float]  # 왼, 아래, 오른, 위(쪽 좌표)
    unknown: bool  # 어떤 글자인지 파일에 없음


@dataclass
class Piece:
    """한 번에 넣을 글자 줄 또는 모르는 글자 하나."""

    chars: list[Char]
    unknown: bool = False

    @property
    def text(self) -> str:
        return "".join(c.text for c in self.chars)


def _address(obj) -> int:
    return ctypes.cast(obj, ctypes.c_void_p).value or 0


NOT_TEXT = re.compile(r"math|symbol|cmsy|cmmi|cmex|msam|msbm|ding|esint|pack|icon|awesome", re.I)


def font_name(raw, font) -> str:
    n = raw.FPDFFont_GetBaseFontName(font, None, 0)
    if n <= 1:
        return ""
    buf = ctypes.create_string_buffer(n)
    raw.FPDFFont_GetBaseFontName(font, buf, n)
    return buf.value.decode("latin-1", errors="replace")


def _codes_are_text(raw, obj) -> bool:
    """글자 대응표가 없어도 글자 코드가 곧 글자인 글꼴인지: 이름이 있는 Type 3(matplotlib 이 기본으로 저장하는 꼴).
    이름 없는 Type 3(옛 LaTeX)과 수식 · 기호 글꼴은 코드가 다른 뜻일 수 있어 믿지 않는다."""
    font = raw.FPDFTextObj_GetFont(obj)
    if not font:
        return False
    size = ctypes.c_size_t()
    has_file = bool(raw.FPDFFont_GetFontData(font, None, 0, size)) and size.value > 0
    name = font_name(raw, font).split("+", 1)[-1]
    return not has_file and len(name) >= 3 and NOT_TEXT.search(name) is None


def read_chars(raw, textpage) -> dict[int, list[Char]]:
    """글자 덩어리(주소) → 글자들. PDFium 이 넣은 빈칸은 앞 덩어리에 붙는다."""
    out: dict[int, list[Char]] = {}
    trusted: dict[int, bool] = {}
    x, y = ctypes.c_double(), ctypes.c_double()
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    for i in range(raw.FPDFText_CountChars(textpage)):
        obj = raw.FPDFText_GetTextObject(textpage, i)
        if not obj:
            continue
        code = raw.FPDFText_GetUnicode(textpage, i)
        raw.FPDFText_GetCharOrigin(textpage, i, x, y)
        raw.FPDFText_GetCharBox(textpage, i, left, right, bottom, top)
        char = chr(code) if 0 < code < 0x110000 else ""
        unknown = False
        if raw.FPDFText_IsHyphen(textpage, i) == 1:
            char = "-"
        elif (raw.FPDFText_HasUnicodeMapError(textpage, i) == 1 and not (code >= 32 and _trust(raw, obj, trusted))) or 0xE000 <= code < 0xF900 or (code < 32 and char not in "\t\r\n") or code in (0xFFFD, 0xFFFE, 0xFFFF):
            unknown = True
        elif char in "\t\r\n":
            char = " "
        out.setdefault(_address(obj), []).append(Char(char, x.value, y.value, (left.value, bottom.value, right.value, top.value), unknown))
    return out


def _trust(raw, obj, seen: dict[int, bool]) -> bool:
    key = _address(raw.FPDFTextObj_GetFont(obj))
    if key not in seen:
        seen[key] = _codes_are_text(raw, obj)
    return seen[key]


def plain(text: str) -> tuple[str, bool]:
    """수식용 기울인 글자(𝜋, 𝑥 …)를 보통 글자로. (글자, 기울임)."""
    if not any(0x1D400 <= ord(c) <= 0x1D7FF for c in text):
        return text, False
    italic = any("ITALIC" in unicodedata.name(c, "") for c in text)
    return "".join(unicodedata.normalize("NFKC", c) if 0x1D400 <= ord(c) <= 0x1D7FF else c for c in text), italic


def solve_ligatures(chars: list[Char], words: set[str]) -> None:
    """모르는 글자가 낱말 속 합친 글자이면, 그 논문의 다른 곳에 같은 낱말이 있을 때만 채운다(con?dence → confidence)."""
    for i, c in enumerate(chars):
        if not c.unknown:
            continue
        before = re.search(r"[A-Za-z]*$", "".join(x.text if not x.unknown else " " for x in chars[:i]))
        after = re.match(r"[A-Za-z]*", "".join(x.text if not x.unknown else " " for x in chars[i + 1:]))
        a, b = before.group(0) if before else "", after.group(0) if after else ""
        if len(a) + len(b) < 2:
            continue
        found = [lig for lig in LIGATURES if (a + lig + b).lower() in words]
        if len(found) == 1:
            c.text, c.unknown = found[0], False


def pieces(chars: list[Char], size: float, direction: tuple[float, float]) -> list[Piece]:
    """멀리 떨어진 곳과 모르는 글자에서 나눈다. direction 은 글자 줄 방향(쪽 좌표), size 는 쪽 좌표 크기."""
    out: list[Piece] = []
    last: Char | None = None
    for c in chars:
        if c.text.isspace() and not c.unknown:
            if out and not out[-1].unknown:
                out[-1].chars.append(c)
            continue
        far = last is not None and abs((c.x - last.x) * direction[0] + (c.y - last.y) * direction[1]) > FAR * size
        if c.unknown:
            out.append(Piece([c], True))
        elif not out or out[-1].unknown or far:
            out.append(Piece([c]))
        else:
            out[-1].chars.append(c)
        last = c
    return out


def font_of(raw, obj) -> tuple[str, bool, bool]:
    """(편집기 글꼴, 굵게, 기울임)."""
    font = raw.FPDFTextObj_GetFont(obj)
    if not font:
        return "arial", False, False
    name = font_name(raw, font)
    flags = raw.FPDFFont_GetFlags(font)
    key, bold, italic = font_key(name, serif_flag=flags > 0 and bool(flags & 2))
    bold = bold or raw.FPDFFont_GetWeight(font) >= 600
    angle = ctypes.c_int()
    if raw.FPDFFont_GetItalicAngle(font, angle):
        italic = italic or angle.value != 0
    return key, bold, italic


def words_of(pdf) -> set[str]:
    """논문 전체의 낱말(소문자). 합친 글자를 확인할 때만 부른다."""
    out: set[str] = set()
    for i in range(min(len(pdf), 60)):
        textpage = pdf[i].get_textpage()
        try:
            text = unicodedata.normalize("NFKC", textpage.get_text_range() or "")
        finally:
            textpage.close()
        out.update(w.lower() for w in re.findall(r"[A-Za-z]{3,}", text))
    return out
