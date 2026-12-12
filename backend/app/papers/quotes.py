"""PDF 쪽마다 글자를 뽑고, AI 가 인용한 문장이 정말 그 쪽에 있는지 확인한다.

AI 가 만든 인용은 믿지 않는다: 띄어쓰기 · 줄바꿈 · 하이픈 줄넘김 · 특수 문자(−, –, ', ") 차이만 맞춰 보고,
원문에 없으면 verified = False 로 돌려 화면이 '인용 확인 안 됨'으로 보여 준다.
"""

from __future__ import annotations

import re
import unicodedata

from app.lazy import lazy
from app.pdfium import one_at_a_time
pdfium = lazy("pypdfium2")


_DASHES = dict.fromkeys(map(ord, "‐‑‒–—−­"), "-")
_QUOTES = dict.fromkeys(map(ord, "‘’‛′"), "'") | dict.fromkeys(map(ord, "“”″"), '"')


def normalize(text: str) -> str:
    """비교용: 호환 문자 펼치기, 대시 · 따옴표 통일, 줄 끝 하이픈 잇기, 공백 없애기, 소문자."""
    text = unicodedata.normalize("NFKC", text).translate(_DASHES).translate(_QUOTES)
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"\s+", "", text).lower()


@one_at_a_time
def page_texts(pdf: bytes) -> list[str]:
    """쪽마다 글자(1쪽이 [0])."""
    doc = pdfium.PdfDocument(pdf)
    try:
        out = []
        for i in range(len(doc)):
            textpage = doc[i].get_textpage()
            try:
                out.append(textpage.get_text_range() or "")
            finally:
                textpage.close()
        return out
    finally:
        doc.close()


def find_quote(quote: str, pages: list[str], hint: int | None) -> int | None:
    """인용이 있는 쪽 번호(1부터). 말한 쪽(hint)을 먼저 보고, 없으면 모든 쪽. 못 찾으면 None. 너무 짧은 인용(8자 미만)은 확인하지 않는다."""
    needle = normalize(quote)
    if len(needle) < 8:
        return None
    order = list(range(len(pages)))
    if hint is not None and 1 <= hint <= len(pages):
        order.remove(hint - 1)
        order.insert(0, hint - 1)
    for index in order:
        if needle in normalize(pages[index]):
            return index + 1
    return None
